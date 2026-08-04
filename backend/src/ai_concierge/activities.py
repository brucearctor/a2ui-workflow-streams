"""Temporal activities for the AI Concierge.

With ADK, the LLM calls and tool calls are handled by TemporalModel and
activity_tool respectively. This file only contains non-ADK activities.
"""
from __future__ import annotations

import logging
import os

from temporalio import activity

logger = logging.getLogger(__name__)

TEMPORAL_HOST = os.environ.get('TEMPORAL_HOST', 'localhost:7233')


@activity.defn
async def start_order_workflow(customer: str, items: list[dict]) -> str:
    """Start a real OrderTracking workflow. Returns the workflow ID."""
    from uuid import uuid4
    from temporalio.client import Client
    from src.order_tracking.workflows import OrderWorkflow
    from src.order_tracking.types import OrderInput, OrderItem

    client = await Client.connect(TEMPORAL_HOST)
    workflow_id = f'order-{uuid4().hex[:8]}'
    order_input = OrderInput(
        customer=customer,
        address='123 Demo Street',
        items=[OrderItem(**item) for item in items],
    )
    await client.start_workflow(
        OrderWorkflow.run,
        order_input,
        id=workflow_id,
        task_queue='order-tracking',
    )
    logger.info(f'Started order workflow: {workflow_id}')
    return workflow_id
