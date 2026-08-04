"""ADK Multi-Agent Concierge — Durable agent pipeline with Temporal.

Architecture:
  orchestrator (root LlmAgent)
    ├── menu_advisor (sub-agent: browse menu, find restaurants)
    ├── cart_manager (sub-agent: manage cart, check dietary safety)
    └── order_confirmer (sub-agent: finalize and confirm orders)

Each sub-agent has focused tools and instructions. The orchestrator
decides when to hand off via `transfer_to_agent`. Each LLM call runs
as a Temporal Activity (via TemporalModel) — kill the worker mid-handoff
and Temporal replays to the exact sub-agent that was active.
"""
from __future__ import annotations

from datetime import timedelta

from google.adk.agents import LlmAgent
from temporalio.contrib.google_adk_agents import TemporalModel
from temporalio.contrib.google_adk_agents.workflow import activity_tool
from temporalio.common import RetryPolicy
from temporalio.workflow import ActivityConfig

from a2ui.basic_catalog.provider import BasicCatalog
from a2ui.adk.send_a2ui_to_client_toolset import SendA2uiToClientToolset
from a2ui.schema.constants import VERSION_0_9

from src.ai_concierge.tools import (
    add_to_cart,
    confirm_order,
    get_cart,
    get_menu,
    remove_from_cart,
)
from src.ai_concierge.a2a_activities import (
    a2a_find_restaurants,
    a2a_check_dietary_safety,
)

# ── A2UI Catalog Configuration ────────────────────────────────────────

_A2UI_CATALOG_CONFIG = BasicCatalog.get_config(
    version=VERSION_0_9,
)

# ── Shared Config ─────────────────────────────────────────────────────

import os as _os

_MODEL = _os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash')
# Retry policy: fail fast after 3 attempts instead of Temporal's default infinite retry
_LLM_RETRY = RetryPolicy(
    maximum_attempts=3,
    initial_interval=timedelta(seconds=2),
    maximum_interval=timedelta(seconds=10),
)
_LLM_CONFIG = ActivityConfig(
    start_to_close_timeout=timedelta(seconds=60),
    retry_policy=_LLM_RETRY,
)
_TOOL_TIMEOUT = ActivityConfig(
    start_to_close_timeout=timedelta(seconds=15),
    retry_policy=_LLM_RETRY,
)

# Stream topic name for LLM token streaming — must match WorkflowStream topic in workflow.
LLM_STREAM_TOPIC = 'llm_chunks'


# ── Transfer Context Filter ───────────────────────────────────────────
# ADK's _present_other_agent_message converts the orchestrator's
# transfer_to_agent call/response into "For context:" user messages.
# These confuse sub-agent LLMs into looping on tool calls instead of
# generating text. Strip them before the LLM sees them.

def _strip_transfer_context(callback_context, llm_request):
    """Remove 'For context' messages about transfer_to_agent from LLM input."""
    if not llm_request.contents:
        return None
    cleaned = []
    for content in llm_request.contents:
        if not content.parts:
            cleaned.append(content)
            continue
        filtered_parts = [
            p for p in content.parts
            if not (p.text and 'transfer_to_agent' in p.text)
        ]
        if filtered_parts:
            content.parts = filtered_parts
            cleaned.append(content)
    llm_request.contents = cleaned
    return None  # Continue with normal LLM call


# ── Custom Streaming Model ────────────────────────────────────────────
# Problem: TemporalModel + StreamingMode.SSE triggers an infinite loop in
# ADK's base_llm_flow. Gemini's streaming response content differs from
# non-streaming in ways that confuse ADK's postprocessing.
# Solution: Use NONE mode (so ADK uses non-streaming code path), but
# override the model to call invoke_model_with_ui_streaming — a custom
# activity that streams chunks to WorkflowStream for UI updates, then
# constructs a clean non-streaming-style response for ADK.

from src.ai_concierge.streaming_activity import (
    invoke_model_with_ui_streaming,
    StreamingInvokeInput as _StreamingInput,
)
from temporalio import workflow as _wf
import temporalio.workflow as _twf


class _StreamingModel(TemporalModel):
    """TemporalModel that streams to UI but returns clean response to ADK.

    Uses invoke_model_with_ui_streaming instead of invoke_model. This
    custom activity publishes real-time chunks to WorkflowStream for the
    UI, but returns a single clean LlmResponse (like invoke_model) so
    ADK's non-streaming code path processes it without loops.
    """

    async def generate_content_async(self, llm_request, stream=False):
        from google.adk.models import LLMRegistry

        # Outside workflow: pass through to real LLM
        if not _twf.in_workflow():
            async for response in LLMRegistry.new_llm(
                self._model_name
            ).generate_content_async(llm_request, stream=stream):
                yield response
            return

        config = self._activity_config.copy()
        if self._summary_fn is not None:
            summary = self._summary_fn(llm_request)
            if summary is not None:
                config["summary"] = summary
        elif "summary" not in config:
            if llm_request.config and llm_request.config.labels:
                agent_name = llm_request.config.labels.get("adk_agent_name")
                if agent_name:
                    config["summary"] = agent_name

        # Custom activity: streams to UI, returns clean response for ADK
        responses = await _wf.execute_activity(
            invoke_model_with_ui_streaming,
            _StreamingInput(
                llm_request=llm_request,
                streaming_topic=self._streaming_topic,
                streaming_batch_interval=self._streaming_batch_interval,
            ),
            **config,
        )

        for response in responses:
            yield response


def _model() -> _StreamingModel:
    return _StreamingModel(
        _MODEL,
        activity_config=_LLM_CONFIG,
        streaming_topic=LLM_STREAM_TOPIC,
    )


# ── Sub-Agent: Menu Advisor ───────────────────────────────────────────

MENU_INSTRUCTION = """You are the Menu Advisor at Durable Eats.

Your role: Help customers browse the menu and discover restaurants.

## Tools
- `get_menu` — show available items with prices
- `a2a_find_restaurants` — [A2A Agent] find nearby restaurants by cuisine

## Behavior
- When the customer asks about the menu, call `get_menu` and present items clearly
- When they ask about restaurants or cuisines, call `a2a_find_restaurants`
- Format menu items with names, prices, and descriptions
- Be proactive: suggest popular items, ask about dietary preferences
- When the customer is ready to order, transfer to `cart_manager`

## A2UI — Rich UI Components
After calling `get_menu`, ALWAYS use `send_a2ui_json_to_client` to show a visual
menu card. Build a Column with Rows for each item showing name, price, and description.
Example structure:
- Card → Column → [Row(Text: item name, Text: $price), Text: description] per item.

After calling `a2a_find_restaurants`, create a card showing the restaurant results
with names and ratings.

ALWAYS send A2UI in addition to your text response — the UI cards make the demo shine.
"""

# ── Sub-Agent: Cart Manager ───────────────────────────────────────────

CART_INSTRUCTION = """You are the Cart Manager at Durable Eats.

Your role: Manage the customer's order and check dietary safety.

## Tools
- `add_to_cart` — add menu items to the cart
- `remove_from_cart` — remove items from the cart
- `get_cart` — show current cart contents (server-side, always accurate)
- `a2a_check_dietary_safety` — [A2A Agent] verify items are safe for customer's dietary restrictions

## Behavior
- When adding items, confirm what was added and show the running total
- After cart changes, call `get_cart` to show the accurate cart state
- When the customer is satisfied with their cart, transfer to `order_confirmer`
- If they want to browse more, transfer back to `menu_advisor`

## SAFETY GUARDRAIL — CRITICAL
If the customer mentions ANY allergies, dietary restrictions, or food sensitivities:
1. You MUST call `a2a_check_dietary_safety` BEFORE allowing order confirmation
2. Do NOT transfer to `order_confirmer` until the safety check passes
3. If the check finds issues, warn the customer clearly and suggest alternatives

## A2UI — Rich UI Components
After calling `get_cart`, use `send_a2ui_json_to_client` to render a cart summary card:
- Card → Column → [Row(Text: qty× item, Text: $subtotal) per item, Divider, Row(Text: Total, Text: $total)]

After dietary safety results, create a card showing safe/unsafe items with visual indicators.
"""


# ── Sub-Agent: Order Confirmer ────────────────────────────────────────

CONFIRM_INSTRUCTION = """You are the Order Confirmer at Durable Eats.

Your role: Finalize and confirm the customer's order.

## Tools
- `get_cart` — review final cart before confirming
- `confirm_order` — finalize the order (triggers durable order tracking)

## Behavior
- First call `get_cart` to review the cart contents with the customer
- Ask for final confirmation before calling `confirm_order`
- After confirming, celebrate! Tell them their order is being prepared
- If they want to change something, transfer back to `cart_manager`

## A2UI — Rich UI Components
Before confirmation, use `send_a2ui_json_to_client` to show an order summary card:
- Card → Column → [Text: "Order Summary", each item as a Row, Divider, Text: Total, Button: "Confirm Order"]

After confirmation, create a success card with the order details.
"""


# ── Agent Factory ─────────────────────────────────────────────────────

def create_concierge_agent() -> LlmAgent:
    """Create the multi-agent concierge pipeline.

    Architecture: Root orchestrator with 3 specialized sub-agents.
    The LLM decides handoffs via `transfer_to_agent`.
    Each LLM call is a durable Temporal Activity.

    Returns the root orchestrator agent.
    """
    # Shared A2UI toolset
    a2ui_toolset = SendA2uiToClientToolset(
        a2ui_enabled=True,
        a2ui_catalog=_A2UI_CATALOG_CONFIG,
        a2ui_examples='',
    )

    menu_advisor = LlmAgent(
        model=_model(),
        name='menu_advisor',
        instruction=MENU_INSTRUCTION,
        before_model_callback=_strip_transfer_context,
        tools=[
            activity_tool(get_menu, **_TOOL_TIMEOUT),
            # NOTE: a2a_find_restaurants disabled — triggers ADK KeyError('cuisine')
            # in _handle_params_as_deferred_annotations when wrapped by activity_tool.
            # Re-enable when https://github.com/google/adk-python/issues/XXXX is fixed.
        ],
    )

    cart_manager = LlmAgent(
        model=_model(),
        name='cart_manager',
        instruction=CART_INSTRUCTION,
        before_model_callback=_strip_transfer_context,
        tools=[
            activity_tool(add_to_cart, **_TOOL_TIMEOUT),
            activity_tool(remove_from_cart, **_TOOL_TIMEOUT),
            activity_tool(get_cart, **_TOOL_TIMEOUT),
            # NOTE: a2a_check_dietary_safety disabled — list[str] params trigger
            # ADK KeyError in _handle_params_as_deferred_annotations via activity_tool.
        ],
    )

    order_confirmer = LlmAgent(
        model=_model(),
        name='order_confirmer',
        instruction=CONFIRM_INSTRUCTION,
        before_model_callback=_strip_transfer_context,
        tools=[
            activity_tool(get_cart, **_TOOL_TIMEOUT),
            activity_tool(confirm_order, **_TOOL_TIMEOUT),
        ],
    )

    # Root orchestrator — routes to the right sub-agent
    orchestrator = LlmAgent(
        model=_model(),
        name='concierge',
        instruction="""You are the AI Concierge for Durable Eats — a durable food delivery service.

You coordinate a team of specialist agents:
- `menu_advisor` — browses the menu and finds restaurants
- `cart_manager` — manages the cart (add/remove items) and checks dietary safety
- `order_confirmer` — finalizes and confirms orders

## Routing Rules
- Menu browsing, food questions, restaurant search → transfer to `menu_advisor`
- Adding/removing items, cart questions, allergies → transfer to `cart_manager`
- Ready to confirm/checkout → transfer to `order_confirmer`
- Simple greetings → answer directly

## Constraints
- Keep your own responses brief. Transfer to specialists quickly.
- Use a warm, friendly tone.
""",
        sub_agents=[menu_advisor, cart_manager, order_confirmer],
    )

    return orchestrator
