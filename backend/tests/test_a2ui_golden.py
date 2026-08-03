"""Golden file test — generates the complete A2UI message sequence for a full
order flow and compares against a saved golden file.

Run `pytest --update-golden` or delete the golden file to regenerate.
"""

from __future__ import annotations

import json
import os

import pytest

from src.order_tracking.types import OrderState, OrderItem
from src.order_tracking.a2ui_messages import (
    create_order_surface,
    build_order_components,
    build_order_data,
    update_stage,
)

GOLDEN_DIR = os.path.join(os.path.dirname(__file__), 'golden')


def generate_full_flow() -> list[dict]:
    """Create an OrderState and call all message builders in order.

    Sequence: create_surface → build_components → build_data →
              update_stage(confirmed) → update_stage(preparing) →
              update_stage(shipped) → update_stage(delivered)
    """
    state = OrderState(
        order_id='TEST123',
        customer='Test Customer',
        address='123 Test St',
        items=[OrderItem('Pizza', 2, 12.0), OrderItem('Salad', 1, 8.5)],
        total=32.5,
    )

    messages: list[dict] = []

    # Initial surface setup
    messages.extend(create_order_surface())
    messages.extend(build_order_components(state))
    messages.extend(build_order_data(state))

    # Stage transitions
    state.stage = 'confirmed'
    messages.extend(update_stage('confirmed', state))

    state.stage = 'preparing'
    messages.extend(update_stage('preparing', state))

    # Set tracking info before shipped
    state.driver_name = 'Maria'
    state.tracking_number = 'TRK-7829'
    state.eta = '15 min'
    state.stage = 'shipped'
    messages.extend(update_stage('shipped', state))

    state.stage = 'delivered'
    messages.extend(update_stage('delivered', state))

    return messages


def test_golden_file():
    """Compare generated A2UI message sequence against golden file.

    If the golden file does not exist, it is created and the test is skipped
    so the next run will validate against it. If it exists and the output
    differs, the test fails with guidance on how to update.
    """
    golden_path = os.path.join(GOLDEN_DIR, 'full_order_flow.json')
    messages = generate_full_flow()
    actual = json.dumps(messages, indent=2, sort_keys=True)

    if not os.path.exists(golden_path):
        os.makedirs(GOLDEN_DIR, exist_ok=True)
        with open(golden_path, 'w') as f:
            f.write(actual)
        pytest.skip('Golden file created. Re-run to validate.')

    with open(golden_path) as f:
        expected = f.read()

    assert actual == expected, (
        'A2UI output changed! If intentional, delete '
        f'{golden_path} and re-run to update.'
    )
