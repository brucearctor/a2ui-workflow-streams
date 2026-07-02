"""FastAPI server with SSE streaming for A2UI Workflow Streams."""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse
from temporalio.client import Client
from temporalio.contrib.workflow_streams import WorkflowStreamClient
from temporalio.service import RPCError

from src.order_tracking.workflows import OrderWorkflow
from src.order_tracking.types import OrderInput, OrderItem
from src.approval.workflows import ApprovalWorkflow
from src.approval.types import ApprovalInput, ExpenseItem
from src.shared.worker_manager import worker_manager

logger = logging.getLogger(__name__)

app = FastAPI(title='A2UI Workflow Streams Demo')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_methods=['*'],
    allow_headers=['*'],
)

_temporal_client: Client | None = None

# Track active SSE clients per workflow
_client_counts: dict[str, int] = defaultdict(int)


async def get_client() -> Client:
    global _temporal_client
    if _temporal_client is None:
        _temporal_client = await Client.connect('localhost:7233')
    return _temporal_client


# ── Demo Workflow ────────────────────────────────────────────────────

DEMO_ORDER = OrderInput(
    customer='Demo User',
    address='456 Market St, San Francisco, CA',
    items=[
        OrderItem(name='Margherita Pizza', qty=2, price=12.0),
        OrderItem(name='Caesar Salad', qty=1, price=8.5),
        OrderItem(name='Sparkling Water', qty=2, price=3.0),
    ],
    demo_mode=True,
)


@app.get('/api/demo')
async def get_or_create_demo():
    """Return a running demo workflow ID.

    If a demo workflow is already running, return its ID.
    Otherwise, start a new one.
    """
    client = await get_client()
    demo_id = 'demo-order-live'

    # Check if the demo workflow is already running
    try:
        handle = client.get_workflow_handle(demo_id)
        desc = await handle.describe()
        if desc.status in (1, 2):  # RUNNING or COMPLETED
            if desc.status == 1:  # RUNNING
                return {'workflow_id': demo_id, 'status': 'running'}
    except RPCError:
        pass

    # Start a new demo workflow
    await client.start_workflow(
        OrderWorkflow.run,
        DEMO_ORDER,
        id=demo_id,
        task_queue='order-tracking',
    )
    return {'workflow_id': demo_id, 'status': 'started'}


# ── Order Sessions ───────────────────────────────────────────────────

class CreateOrderRequest(BaseModel):
    customer: str
    address: str = ''
    items: list[dict]  # [{name, qty, price}]


@app.post('/api/sessions')
async def create_session(body: CreateOrderRequest):
    client = await get_client()
    workflow_id = f'order-{uuid4().hex[:8]}'
    order_input = OrderInput(
        customer=body.customer,
        address=body.address or '123 Main St, San Francisco, CA',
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
    try:
        if signal_name == 'cancel_order':
            await handle.signal(OrderWorkflow.cancel_order)
        elif signal_name == 'fast_forward':
            await handle.signal(OrderWorkflow.fast_forward)
        elif signal_name == 'user_action':
            await handle.signal(OrderWorkflow.user_action, body or {})
        else:
            return {'error': f'Unknown signal: {signal_name}'}, 400
    except Exception as e:
        logger.warning(f'Signal {signal_name} failed for {workflow_id}: {e}')
        return {'error': str(e)}
    return {'ok': True}


# ── Client Count ─────────────────────────────────────────────────────

@app.get('/api/sessions/{workflow_id}/clients')
async def get_client_count(workflow_id: str):
    return {'count': _client_counts.get(workflow_id, 0)}


# ── SSE Stream ───────────────────────────────────────────────────────

@app.get('/api/sessions/{workflow_id}/stream')
async def stream_events(workflow_id: str, request: Request, from_offset: int = 0):
    client = await get_client()
    ws = WorkflowStreamClient.create(client, workflow_id)

    # Use Last-Event-ID header from EventSource reconnect if available
    last_event_id = request.headers.get('last-event-id')
    offset = int(last_event_id) + 1 if last_event_id else from_offset

    async def event_generator():
        _client_counts[workflow_id] += 1
        count = _client_counts[workflow_id]
        logger.info(f'Client connected to {workflow_id} (total: {count})')

        # Send current client count
        yield {
            'event': 'clients',
            'data': json.dumps({'count': count}),
        }

        try:
            async for item in ws.topic('a2ui', type=dict).subscribe(from_offset=offset):
                yield {'id': str(item.offset), 'data': json.dumps(item.data)}
        except Exception as e:
            logger.info(f'Stream ended for {workflow_id}: {e}')
        finally:
            _client_counts[workflow_id] = max(0, _client_counts[workflow_id] - 1)
            logger.info(f'Client disconnected from {workflow_id} (total: {_client_counts[workflow_id]})')

        # Stream ended (workflow completed)
        yield {'event': 'done', 'data': json.dumps({'reason': 'workflow_completed'})}

    return EventSourceResponse(event_generator())


# ── Approval Workflow ────────────────────────────────────────────────

class CreateApprovalRequest(BaseModel):
    requester: str
    title: str
    items: list[dict]  # [{description, amount, category}]
    justification: str


@app.post('/api/approvals')
async def create_approval(body: CreateApprovalRequest):
    client = await get_client()
    workflow_id = f'approval-{uuid4().hex[:8]}'
    approval_input = ApprovalInput(
        requester=body.requester,
        title=body.title,
        items=[ExpenseItem(**item) for item in body.items],
        justification=body.justification,
    )
    await client.start_workflow(
        ApprovalWorkflow.run,
        approval_input,
        id=workflow_id,
        task_queue='order-tracking',
    )
    return {'workflow_id': workflow_id}


@app.get('/api/approvals/{workflow_id}/stream/{role}')
async def stream_approval(workflow_id: str, role: str, request: Request, from_offset: int = 0):
    """Role-based SSE stream. role = 'requester' | 'approver'."""
    if role not in ('requester', 'approver'):
        return {'error': f'Unknown role: {role}'}, 400

    client = await get_client()
    topic_name = f'{role}-ui'
    ws = WorkflowStreamClient.create(client, workflow_id)

    last_event_id = request.headers.get('last-event-id')
    offset = int(last_event_id) + 1 if last_event_id else from_offset

    async def event_generator():
        _client_counts[workflow_id] += 1
        yield {'event': 'clients', 'data': json.dumps({'count': _client_counts[workflow_id]})}
        try:
            async for item in ws.topic(topic_name, type=dict).subscribe(from_offset=offset):
                yield {'id': str(item.offset), 'data': json.dumps(item.data)}
        except Exception as e:
            logger.info(f'Approval stream ended for {workflow_id}/{role}: {e}')
        finally:
            _client_counts[workflow_id] = max(0, _client_counts[workflow_id] - 1)
        yield {'event': 'done', 'data': json.dumps({'reason': 'workflow_completed'})}

    return EventSourceResponse(event_generator())


@app.post('/api/approvals/{workflow_id}/signal/{signal_name}')
async def signal_approval(workflow_id: str, signal_name: str, body: dict | None = None):
    client = await get_client()
    handle = client.get_workflow_handle(workflow_id)
    try:
        if signal_name == 'fast_forward':
            await handle.signal(ApprovalWorkflow.fast_forward)
        elif signal_name == 'user_action':
            await handle.signal(ApprovalWorkflow.user_action, body or {})
        else:
            return {'error': f'Unknown signal: {signal_name}'}, 400
    except Exception as e:
        logger.warning(f'Signal {signal_name} failed for {workflow_id}: {e}')
        return {'error': str(e)}
    return {'ok': True}


# ── Admin (Demo Controls) ────────────────────────────────────────────

@app.get('/api/admin/worker-status')
async def get_worker_status():
    return worker_manager.status()


@app.post('/api/admin/kill-worker')
async def kill_worker():
    """Kill the worker process. Workflows survive on Temporal Server."""
    result = await worker_manager.kill()
    return result


@app.post('/api/admin/start-worker')
async def start_worker():
    """Start a new worker process."""
    result = await worker_manager.start()
    return result


@app.on_event('startup')
async def startup_event():
    # Auto-start worker if no external worker is running
    # Check by trying to connect - if worker_manager has no process, start one
    pass  # Worker can be started via API or externally via run-demo.sh
