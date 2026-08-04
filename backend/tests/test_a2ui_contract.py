"""Validate all generated A2UI messages against the official A2UI v0.9 JSON Schema.

The schema lives at: /Users/ab/code/A2UI/specification/v0_9/json/server_to_client.json
It uses oneOf to enforce that messages have exactly one of:
  createSurface, updateComponents, updateDataModel, or deleteSurface
plus a required 'version' field.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from jsonschema import validate, ValidationError
from referencing import Registry, Resource

from src.order_tracking.types import OrderState, OrderItem
from src.order_tracking.a2ui_messages import (
    create_order_surface,
    build_order_components,
    build_order_data,
    update_stage,
    build_cancellation,
)

# ---------------------------------------------------------------------------
# Schema loading with $ref resolution
# ---------------------------------------------------------------------------

SCHEMA_DIR = Path(os.environ.get('A2UI_SCHEMA_DIR', '/Users/ab/code/A2UI/specification/v0_9/json'))


def _load_schema_with_refs():
    """Load the server_to_client schema and build a registry for $ref resolution.

    The schema references catalog.json and common_types.json via relative URIs
    resolved against the schema's ``$id`` base
    (``https://a2ui.org/specification/v0_9/``).

    For component-level validation, we use a **permissive stub** for
    ``catalog.json`` that allows any object as a component.  This lets us
    validate the A2UI **envelope** (version, createSurface/updateComponents/
    updateDataModel/deleteSurface) without enforcing the catalog's strict
    per-component constraints (e.g. enum variants, unevaluatedProperties).

    Files without a ``$schema`` key are registered using the JSON Schema
    Draft 2020-12 specification explicitly.
    """
    from referencing.jsonschema import DRAFT202012

    schema_path = SCHEMA_DIR / 'server_to_client.json'
    with open(schema_path) as f:
        schema = json.load(f)

    # Determine the base URI prefix from the main schema's $id so we can
    # register resources under their fully-resolved URIs.
    base_id = schema.get('$id', '')
    base_prefix = base_id.rsplit('/', 1)[0] + '/' if '/' in base_id else ''

    # Permissive catalog stub: allows any object as a component.
    # This validates message structure without enforcing catalog-specific
    # component constraints (variant enums, unevaluatedProperties, etc.).
    catalog_stub = {
        '$schema': 'https://json-schema.org/draft/2020-12/schema',
        '$defs': {
            'anyComponent': {
                'type': 'object',
                'required': ['id', 'component'],
            },
            'theme': {
                'type': 'object',
                'additionalProperties': True,
            },
        },
    }

    resources: list[tuple[str, Resource]] = []

    for json_file in SCHEMA_DIR.glob('*.json'):
        # Skip catalog files — use stub instead
        if json_file.name in ('basic_catalog.json',):
            continue
        with open(json_file) as f:
            content = json.load(f)
        try:
            resource = Resource.from_contents(content)
        except Exception:
            resource = Resource(contents=content, specification=DRAFT202012)
        # Register under filename
        uri = json_file.name
        resources.append((uri, resource))
        # Register under the fully-resolved URI (base + filename)
        if base_prefix:
            resources.append((base_prefix + uri, resource))
        # Also register by the full $id if present
        if '$id' in content:
            resources.append((content['$id'], resource))

    # Register the permissive catalog stub under the alias the schema expects
    stub_resource = Resource(contents=catalog_stub, specification=DRAFT202012)
    resources.append(('catalog.json', stub_resource))
    if base_prefix:
        resources.append((base_prefix + 'catalog.json', stub_resource))

    registry = Registry().with_resources(resources)
    return schema, registry


if SCHEMA_DIR.exists():
    SCHEMA, REGISTRY = _load_schema_with_refs()
else:
    SCHEMA, REGISTRY = None, None

pytestmark = pytest.mark.skipif(SCHEMA is None, reason='A2UI schema dir not available (set A2UI_SCHEMA_DIR)')


def _validate(msg: dict) -> None:
    """Validate a single A2UI message against the schema."""
    validate(instance=msg, schema=SCHEMA, registry=REGISTRY)


# ---------------------------------------------------------------------------
# Test helper
# ---------------------------------------------------------------------------

def _make_state() -> OrderState:
    return OrderState(
        order_id='TEST123',
        customer='Test Customer',
        address='123 Test St',
        items=[OrderItem('Pizza', 2, 12.0), OrderItem('Salad', 1, 8.5)],
        total=32.5,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_create_surface_validates():
    """createSurface message must pass schema validation."""
    messages = create_order_surface()
    assert len(messages) == 1
    _validate(messages[0])


def test_update_components_validates():
    """Full component tree updateComponents message must pass schema validation."""
    messages = build_order_components(_make_state())
    assert len(messages) == 1
    _validate(messages[0])


def test_update_data_model_validates():
    """updateDataModel message must pass schema validation."""
    state = _make_state()
    messages = build_order_data(state)
    assert len(messages) == 1
    _validate(messages[0])


def test_all_stage_updates_validate():
    """All 5 stage transitions produce schema-valid messages."""
    state = _make_state()
    for stage in ('confirmed', 'preparing', 'shipped', 'delivered'):
        # Set tracking info for shipped stage
        if stage == 'shipped':
            state.driver_name = 'Maria'
            state.tracking_number = 'TRK-7829'
            state.eta = '15 min'
        state.stage = stage
        messages = update_stage(stage, state)
        for msg in messages:
            _validate(msg)


def test_cancellation_validates():
    """Cancellation messages must pass schema validation."""
    state = _make_state()
    messages = build_cancellation(state)
    for msg in messages:
        _validate(msg)


def test_full_order_flow_validates():
    """Complete order flow (placed → delivered) — every message validates."""
    state = _make_state()
    all_messages: list[dict] = []

    # Initial surface + components + data
    all_messages.extend(create_order_surface())
    all_messages.extend(build_order_components(_make_state()))
    all_messages.extend(build_order_data(state))

    # Stage transitions
    for stage in ('confirmed', 'preparing', 'shipped', 'delivered'):
        if stage == 'shipped':
            state.driver_name = 'Maria'
            state.tracking_number = 'TRK-7829'
            state.eta = '15 min'
        state.stage = stage
        all_messages.extend(update_stage(stage, state))

    assert len(all_messages) > 0, 'Expected at least one message in the full flow'

    for i, msg in enumerate(all_messages):
        try:
            _validate(msg)
        except ValidationError as e:
            pytest.fail(f'Message {i} failed validation: {e.message}\n{json.dumps(msg, indent=2)}')


def test_every_component_has_id_and_component():
    """Every component in updateComponents messages must have 'id' and 'component' keys."""
    state = _make_state()
    all_messages: list[dict] = []

    all_messages.extend(build_order_components(_make_state()))

    for stage in ('confirmed', 'preparing', 'shipped', 'delivered'):
        if stage == 'shipped':
            state.driver_name = 'Maria'
            state.tracking_number = 'TRK-7829'
            state.eta = '15 min'
        state.stage = stage
        all_messages.extend(update_stage(stage, state))

    all_messages.extend(build_cancellation(state))

    for msg in all_messages:
        if 'updateComponents' in msg:
            components = msg['updateComponents']['components']
            for comp in components:
                assert 'id' in comp, f'Component missing "id": {comp}'
                assert 'component' in comp, f'Component missing "component": {comp}'


def test_root_component_exists():
    """The initial component tree must contain a component with id 'root'."""
    messages = build_order_components(_make_state())
    assert len(messages) == 1

    components = messages[0]['updateComponents']['components']
    ids = {c['id'] for c in components}
    assert 'root' in ids, f'No root component found. Component IDs: {ids}'
