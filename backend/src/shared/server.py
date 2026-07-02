"""FastAPI server with SSE streaming for A2UI Workflow Streams."""

from __future__ import annotations

import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse
from temporalio.client import Client
from temporalio.contrib.workflow_streams import WorkflowStreamClient

from src.order_tracking.workflows import OrderWorkflow
from src.order_tracking.types import OrderInput, OrderItem

app = FastAPI(title='A2UI Workflow Streams Demo')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_methods=['*'],
    allow_headers=['*'],
)

_temporal_client: Client | None = None


async def get_client() -> Client:
    global _temporal_client
    if _temporal_client is None:
        _temporal_client = await Client.connect('localhost:7233')
    return _temporal_client


class CreateOrderRequest(BaseModel):
    customer: str
    address: str
    items: list[dict]  # [{name, qty, price}]


@app.post('/api/sessions')
async def create_session(body: CreateOrderRequest):
    client = await get_client()
    workflow_id = f'order-{uuid4().hex[:8]}'
    order_input = OrderInput(
        customer=body.customer,
        address=body.address,
        items=[OrderItem(**item) for item in body.items],
    )
    await client.start_workflow(
        OrderWorkflow.run,
        order_input,
        id=workflow_id,
        task_queue='order-tracking',
    )
    return {'workflow_id': workflow_id}


@app.post('/api/sessions/{workflow_id}/signal/{signal_name}')
async def send_signal(workflow_id: str, signal_name: str, body: dict | None = None):
    client = await get_client()
    handle = client.get_workflow_handle(workflow_id)
    if signal_name == 'cancel_order':
        await handle.signal(OrderWorkflow.cancel_order)
    elif signal_name == 'fast_forward':
        await handle.signal(OrderWorkflow.fast_forward)
    elif signal_name == 'user_action':
        await handle.signal(OrderWorkflow.user_action, body or {})
    else:
        return {'error': f'Unknown signal: {signal_name}'}, 400
    return {'ok': True}


@app.get('/api/sessions/{workflow_id}/stream')
async def stream_events(workflow_id: str, from_offset: int = 0):
    client = await get_client()
    ws = WorkflowStreamClient.create(client, workflow_id)

    async def event_generator():
        async for item in ws.topic('a2ui', type=dict).subscribe(from_offset=from_offset):
            yield {'id': str(item.offset), 'data': json.dumps(item.data)}

    return EventSourceResponse(event_generator())
