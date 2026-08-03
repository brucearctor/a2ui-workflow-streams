"""Temporal worker for Order Tracking + AI Concierge (ADK).

Uses GoogleAdkPlugin + A2uiPassthroughPlugin for:
- Sandbox passthrough (google.adk, google.genai, a2ui, jsonschema)
- Pydantic serialization for ADK data types
- Deterministic time/uuid for workflow replay safety
- Auto-registration of invoke_model activities
"""
from __future__ import annotations

import asyncio
import os

from dotenv import load_dotenv

# Load .env BEFORE imports that check env vars
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '..', '..', '.env'))
load_dotenv()  # also check cwd

import dataclasses

from temporalio.client import Client
from temporalio.contrib.google_adk_agents import GoogleAdkPlugin
from temporalio.plugin import SimplePlugin
from temporalio.worker import Worker
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner

from src.order_tracking.workflows import OrderWorkflow
from src.order_tracking.activities import validate_order, process_payment, assign_driver
from src.approval.workflows import ApprovalWorkflow
from src.approval.activities import validate_expense, process_approval, notify_requester
from src.ai_concierge.workflows import ConciergeWorkflow
from src.ai_concierge.tools import (
    get_menu, add_to_cart, remove_from_cart, get_cart, confirm_order,
)
from src.ai_concierge.a2a_activities import (
    a2a_find_restaurants, a2a_check_dietary_safety,
)
from src.ai_concierge.streaming_activity import invoke_model_with_ui_streaming

# ── ADK Monkey-Patch: orphaned transfer_to_agent function_response ──
# Must be applied HERE (worker.py module level) because:
# 1. Worker subprocess imports this at startup (outside Temporal sandbox)
# 2. Patching in workflows.py doesn't work (sandbox isolates module state)
# Bug: transfer_to_agent creates function_response events whose matching
# function_call belongs to the parent agent. Sub-agents see orphaned
# function_responses that cause ValueError in _rearrange or LLM confusion.
# Fix: strip transfer_to_agent function_responses before _rearrange runs.
# Tested on ADK 1.37.0+. Remove when fixed upstream.
import google.adk.flows.llm_flows.contents as _contents_mod

_orig_rearrange = _contents_mod._rearrange_events_for_latest_function_response


def _patched_rearrange(events):
    """Strip orphaned function_response events before rearranging.

    In multi-agent setups, sub-agents may see function_responses from the
    parent orchestrator (e.g. transfer_to_agent). These have no matching
    function_call in the sub-agent's event list, causing ValueError.
    Fix: collect all function_call IDs and strip events whose
    function_response IDs are ALL unmatched (orphaned).
    """
    # Collect all function_call IDs across all events
    fc_ids = set()
    for ev in events:
        fcs = ev.get_function_calls()
        if fcs:
            for fc in fcs:
                if fc.id:
                    fc_ids.add(fc.id)

    # Strip events whose function_responses are ALL orphaned
    cleaned = []
    for ev in events:
        frs = ev.get_function_responses()
        if frs:
            fr_ids = {fr.id for fr in frs if fr.id}
            if fr_ids and not (fr_ids & fc_ids):
                continue  # All response IDs are orphaned — drop event
        cleaned.append(ev)

    try:
        return _orig_rearrange(cleaned)
    except ValueError:
        # Fallback: strip the last event if it still has orphans
        if cleaned and cleaned[-1].get_function_responses():
            return cleaned[:-1]
        raise


_contents_mod._rearrange_events_for_latest_function_response = _patched_rearrange

class A2uiPassthroughPlugin(SimplePlugin):
    """Adds a2ui, jsonschema, and referencing to sandbox passthrough.

    Required so A2UI validation can run inside Temporal workflows
    without hitting sandbox restrictions on os.path/platform I/O.
    """

    def __init__(self):
        def add_passthroughs(runner):
            if isinstance(runner, SandboxedWorkflowRunner):
                return dataclasses.replace(
                    runner,
                    restrictions=runner.restrictions.with_passthrough_modules(
                        'a2ui', 'jsonschema', 'referencing', 'attrs',
                        'rpds', 'importlib_resources',
                    ),
                )
            return runner

        super().__init__(
            name='a2ui.PassthroughPlugin',
            workflow_runner=add_passthroughs,
        )


async def main():
    # GoogleAdkPlugin: sandbox, serialization, invoke_model activities
    # A2uiPassthroughPlugin: a2ui/jsonschema sandbox passthrough
    TEMPORAL_HOST = os.environ.get('TEMPORAL_HOST', 'localhost:7233')
    client = await Client.connect(
        TEMPORAL_HOST,
        plugins=[GoogleAdkPlugin(), A2uiPassthroughPlugin()],
    )
    worker = Worker(
        client,
        task_queue='order-tracking',
        workflows=[OrderWorkflow, ApprovalWorkflow, ConciergeWorkflow],
        activities=[
            # Order tracking
            validate_order, process_payment, assign_driver,
            # Approval
            validate_expense, process_approval, notify_requester,
            # Concierge (ADK tools + order starter)
            get_menu, add_to_cart, remove_from_cart, get_cart, confirm_order,
            a2a_find_restaurants, a2a_check_dietary_safety,
            # Custom streaming: streams to UI, returns clean response for ADK
            invoke_model_with_ui_streaming,
        ],
    )
    print('Worker started on task queue: order-tracking')
    print('  Workflows: OrderWorkflow, ApprovalWorkflow, ConciergeWorkflow (ADK)')
    print('  Plugins: GoogleAdkPlugin + A2uiPassthroughPlugin')
    print(f'  Model: {os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")}')

    # Show auth status so you know immediately if AI is live or fallback
    api_key = os.environ.get('GOOGLE_API_KEY', '')
    use_vertex = os.environ.get('GOOGLE_GENAI_USE_VERTEXAI', '').lower() == 'true'
    if api_key:
        print(f'  Auth: ✅ GOOGLE_API_KEY ({api_key[:8]}...)')
    elif use_vertex:
        # Check if ADC exists
        adc_path = os.path.expanduser('~/.config/gcloud/application_default_credentials.json')
        if os.path.exists(adc_path):
            project = os.environ.get('GOOGLE_CLOUD_PROJECT', '(not set)')
            print(f'  Auth: ✅ Vertex AI (project={project})')
        else:
            print('  Auth: ⚠️  Vertex AI enabled but no ADC found!')
            print('         Run: gcloud auth application-default login')
            print('         Falling back to canned responses.')
    else:
        print('  Auth: ℹ️  No API key or Vertex AI — using canned demo responses')
        print('         Set GOOGLE_API_KEY in .env for live AI')

    await worker.run()


if __name__ == '__main__':
    asyncio.run(main())
