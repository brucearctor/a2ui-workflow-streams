"""Custom streaming activity: non-streaming LLM call + simulated token streaming.

Problem: Gemini's streaming responses (stream=True) differ from non-streaming
in ADK v2.6's StreamingResponseAggregator, causing ADK tool-call loops.

Solution: Call the LLM non-streaming (identical to invoke_model, proven stable),
then publish the response text in small chunks to WorkflowStream — simulating
token-by-token streaming for the UI. ADK receives the clean non-streaming
response and processes it without loops.

UI experience: Text appears progressively (~20ms per chunk), nearly
indistinguishable from real streaming. Function calls are published as
single system messages (no simulated streaming needed for those).
"""
from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from datetime import timedelta

from google.adk.models import LLMRegistry
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from typing import Any

from temporalio import activity
from temporalio.contrib.workflow_streams import WorkflowStreamClient

logger = logging.getLogger(__name__)

# Canned responses for demo fallback when LLM is unavailable.
# Aligned with DEMO_MESSAGES in workflows.py for consistent fast-forward flow.
_FALLBACK_RESPONSES = [
    "Welcome to Durable Eats! 🍕 I'm your AI concierge. I can help you browse our menu or place an order. What sounds good?",
    "Here's our menu: **Margherita Pizza** ($12), **Pepperoni Pizza** ($14), **Caesar Salad** ($8.50), **Sparkling Water** ($3), **Tiramisu** ($7.50). What would you like?",
    "Done! I've added 2 Margherita Pizzas to your cart. Anything else?",
    "Added a Caesar Salad. Your cart now has: 2× Margherita Pizza ($24), 1× Caesar Salad ($8.50). Total: **$32.50**.",
    "Your cart: 2× Margherita Pizza ($24), 1× Caesar Salad ($8.50). Total: **$32.50**. Ready to confirm?",
    "Order confirmed! 🎉 You can track your order status in the Order Tracking tab.",
    "You're welcome! Enjoy your meal! 😊",
]
_fallback_counter = 0


def _next_fallback_response() -> LlmResponse:
    """Return the next deterministic demo response when offline or on LLM failure."""
    global _fallback_counter
    fallback_text = _FALLBACK_RESPONSES[
        _fallback_counter % len(_FALLBACK_RESPONSES)
    ]
    _fallback_counter += 1
    return LlmResponse(
        content=types.Content(
            role='model',
            parts=[types.Part.from_text(text=fallback_text)],
        ),
        partial=False,
        finish_reason=types.FinishReason.STOP,
    )


@dataclass
class StreamingInvokeInput:
    """Input for invoke_model_with_ui_streaming."""
    llm_request: LlmRequest
    streaming_topic: str
    streaming_batch_interval: timedelta


async def _collect_with_timeout(
    llm: Any, llm_request: LlmRequest, timeout_seconds: float = 30.0
) -> list[LlmResponse]:
    """Collect LLM responses with a hard timeout for keynote safety."""
    responses: list[LlmResponse] = []
    try:
        async def _collect():
            async for response in llm.generate_content_async(llm_request=llm_request):
                responses.append(response)
        await asyncio.wait_for(_collect(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        logger.warning(f'LLM call timed out after {timeout_seconds}s')
        raise  # Let the outer try/except handle fallback
    return responses


@activity.defn
async def invoke_model_with_ui_streaming(
    input: StreamingInvokeInput,
) -> list[LlmResponse]:
    """Non-streaming LLM call with simulated streaming to UI.

    1. Calls LLM with stream=False (clean response for ADK)
    2. Publishes text in progressive chunks to WorkflowStream (UI streaming)
    3. Returns [clean_response] for ADK processing
    """
    llm_request = input.llm_request
    if os.environ.get('OFFLINE_MODE', '').lower() == 'true':
        responses = [_next_fallback_response()]
    else:
        if llm_request.model is None:
            raise ValueError("No model name provided, could not create LLM.")

        llm = LLMRegistry.new_llm(llm_request.model)
        if not llm:
            raise ValueError(f"Failed to create LLM for model: {llm_request.model}")

        # Call LLM non-streaming (clean response, no aggregator issues)
        try:
            responses = await _collect_with_timeout(llm, llm_request)
        except Exception as e:
            logger.warning(
                f'LLM call failed ({type(e).__name__}: {e}), using demo fallback'
            )
            responses = [_next_fallback_response()]

    if not responses:
        return [LlmResponse(finish_reason=types.FinishReason.STOP, partial=False)]

    # The non-streaming path returns exactly 1 response
    final_response = responses[0]

    # Simulate streaming: publish text chunks to WorkflowStream for UI
    stream = WorkflowStreamClient.from_within_activity(
        batch_interval=input.streaming_batch_interval,
    )
    events = stream.topic(input.streaming_topic, type=LlmResponse)
    async with stream:
        if final_response.content and final_response.content.parts:
            # Extract text parts for progressive streaming
            text_parts = [
                p for p in final_response.content.parts if p.text
            ]
            non_text_parts = [
                p for p in final_response.content.parts if not p.text
            ]

            if text_parts:
                full_text = ''.join(p.text for p in text_parts)
                # Publish progressive chunks (~10 chars per chunk)
                chunk_size = max(10, len(full_text) // 20)  # ~20 chunks max
                for i in range(0, len(full_text), chunk_size):
                    chunk_text = full_text[:i + chunk_size]
                    chunk = LlmResponse(
                        content=types.Content(
                            role='model',
                            parts=[types.Part.from_text(text=chunk_text)],
                        ),
                        partial=True,
                    )
                    events.publish(chunk)
                    activity.heartbeat()

            # Publish non-text parts (function calls) as-is
            for part in non_text_parts:
                events.publish(LlmResponse(
                    content=types.Content(
                        role='model',
                        parts=[part],
                    ),
                    partial=True,
                ))

        # Publish the final complete response
        events.publish(final_response)

    return responses
