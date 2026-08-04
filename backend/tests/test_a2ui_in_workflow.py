"""Integration test: Does A2UI validation work inside a Temporal workflow?

Tests the critical path that was previously broken:
  SendA2uiToClientToolset → jsonschema validation → os.path/platform I/O

With upgraded deps (temporalio 1.31, a2ui-agent-sdk 0.4) +
extra passthrough modules (a2ui, jsonschema, referencing).
"""
from __future__ import annotations

import dataclasses
from datetime import timedelta

import pytest
from temporalio import workflow
from temporalio.client import Client
from temporalio.worker import Worker
from temporalio.contrib.workflow_streams import WorkflowStream

# ── Test Data ────────────────────────────────────────────────────────────

VALID_A2UI_MSG = {
    "version": "v0.9",
    "createSurface": {
        "surfaceId": "test-surface",
        "catalogId": "https://a2ui.org/specification/v0_9/catalogs/basic/catalog.json",
    },
}

VALID_UPDATE = {
    "version": "v0.9",
    "updateComponents": {
        "surfaceId": "test-surface",
        "components": [
            {"id": "root", "component": "Column", "children": ["title"]},
            {"id": "title", "component": "Text", "text": "Hello from Temporal!"},
        ],
    },
}

INVALID_A2UI_MSG = {
    "version": "v0.9",
    "createSurface": {
        "catalogId": "https://a2ui.org/specification/v0_9/catalogs/basic/catalog.json",
    },
}


# ── Test Workflow ────────────────────────────────────────────────────────

@dataclasses.dataclass
class TestInput:
    run_validation: bool = True


@dataclasses.dataclass
class TestResult:
    validator_loaded: bool = False
    valid_msg_ok: bool = False
    invalid_msg_caught: bool = False
    update_msg_ok: bool = False
    stream_published: bool = False
    error: str | None = None


@workflow.defn
class A2uiValidationTestWorkflow:
    """Test workflow that exercises A2UI validation inside the sandbox."""

    @workflow.init
    def __init__(self, input: TestInput):
        self.stream = WorkflowStream()
        self.ui = self.stream.topic("a2ui", type=dict)

    @workflow.run
    async def run(self, input: TestInput) -> TestResult:
        result = TestResult()

        # Test 1: Can we load the A2UI validator inside the workflow?
        try:
            from a2ui.basic_catalog.provider import (
                BasicCatalog, load_from_bundled_resource, BASIC_CATALOG_PATHS,
            )
            from a2ui.schema.constants import (
                VERSION_0_9, SPEC_VERSION_MAP,
                SERVER_TO_CLIENT_SCHEMA_KEY, COMMON_TYPES_SCHEMA_KEY,
                CATALOG_SCHEMA_KEY,
            )
            from a2ui.schema.catalog import A2uiCatalog

            # Load all three schemas from bundled resources
            s2c = load_from_bundled_resource(
                VERSION_0_9, SERVER_TO_CLIENT_SCHEMA_KEY, SPEC_VERSION_MAP
            )
            common = load_from_bundled_resource(
                VERSION_0_9, COMMON_TYPES_SCHEMA_KEY, SPEC_VERSION_MAP
            )
            catalog_raw = load_from_bundled_resource(
                VERSION_0_9, CATALOG_SCHEMA_KEY, BASIC_CATALOG_PATHS
            )

            a2ui_catalog = A2uiCatalog(
                version=VERSION_0_9,
                name="basic",
                s2c_schema=s2c,
                common_types_schema=common,
                catalog_schema=catalog_raw,
            )
            validator = a2ui_catalog.validator
            result.validator_loaded = True
            workflow.logger.info("✅ Validator loaded inside workflow")
        except Exception as e:
            result.error = f"Validator load failed: {type(e).__name__}: {e}"
            workflow.logger.error(f"❌ Validator load failed: {e}")
            return result

        # Test 2: Validate a correct message
        if input.run_validation:
            try:
                validator.validate(VALID_A2UI_MSG)
                result.valid_msg_ok = True
                workflow.logger.info("✅ Valid message validated")
            except Exception as e:
                result.error = f"Valid msg validation failed: {type(e).__name__}: {e}"
                workflow.logger.error(f"❌ Valid msg validation failed: {e}")

        # Test 3: Validate an invalid message (should raise)
        if input.run_validation:
            try:
                validator.validate(INVALID_A2UI_MSG)
                result.error = "Invalid msg should have raised but didn't"
                workflow.logger.error("❌ Invalid msg should have raised")
            except Exception:
                result.invalid_msg_caught = True
                workflow.logger.info("✅ Invalid message correctly rejected")

        # Test 4: Validate an update message
        if input.run_validation:
            try:
                validator.validate(VALID_UPDATE)
                result.update_msg_ok = True
                workflow.logger.info("✅ Update message validated")
            except Exception as e:
                result.error = f"Update msg validation failed: {type(e).__name__}: {e}"
                workflow.logger.error(f"❌ Update msg validation failed: {e}")

        # Test 5: Publish to WorkflowStream
        try:
            self.ui.publish(VALID_A2UI_MSG)
            self.ui.publish(VALID_UPDATE)
            result.stream_published = True
            workflow.logger.info("✅ Messages published to stream")
        except Exception as e:
            result.error = f"Stream publish failed: {type(e).__name__}: {e}"
            workflow.logger.error(f"❌ Stream publish failed: {e}")

        return result


# ── Runner ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a2ui_in_workflow(configured_client: Client):
    """Test A2UI schema validation within a sandboxed workflow runner."""
    async with Worker(
        configured_client,
        task_queue="a2ui-test",
        workflows=[A2uiValidationTestWorkflow],
    ):
        result = await configured_client.execute_workflow(
            A2uiValidationTestWorkflow.run,
            TestInput(run_validation=True),
            id="a2ui-validation-test",
            task_queue="a2ui-test",
            execution_timeout=timedelta(seconds=30),
        )

        assert result.validator_loaded is True
        assert result.valid_msg_ok is True
        assert result.invalid_msg_caught is True
        assert result.update_msg_ok is True
        assert result.stream_published is True
        assert result.error is None
