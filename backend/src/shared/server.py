"""FastAPI server with SSE streaming for A2UI Workflow Streams."""

from __future__ import annotations

import asyncio
import os

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '..', '..', '..', '.env'))
load_dotenv()
import json
import logging
import time
from collections import defaultdict
from uuid import uuid4

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

_rate_limits: dict[str, list[float]] = defaultdict(list)
RATE_LIMIT_MAX = 30  # requests per window
RATE_LIMIT_WINDOW = 60  # seconds

def _check_rate_limit(client_id: str) -> bool:
    """Returns True if rate limited."""
    now = time.time()
    timestamps = _rate_limits[client_id]
    # Remove old entries
    _rate_limits[client_id] = [t for t in timestamps if now - t < RATE_LIMIT_WINDOW]
    if len(_rate_limits[client_id]) >= RATE_LIMIT_MAX:
        return True
    _rate_limits[client_id].append(now)
    return False
from sse_starlette.sse import EventSourceResponse
from temporalio.client import Client
from temporalio.contrib.workflow_streams import WorkflowStreamClient
from temporalio.service import RPCError

from src.order_tracking.workflows import OrderWorkflow
from src.order_tracking.types import OrderInput, OrderItem
from src.approval.workflows import ApprovalWorkflow
from src.approval.types import ApprovalInput, ExpenseItem
from src.ai_concierge.workflows import ConciergeWorkflow
from src.ai_concierge.types import ConciergeInput
from src.shared.worker_manager import worker_manager

import os

logger = logging.getLogger(__name__)

TEMPORAL_HOST = os.environ.get('TEMPORAL_HOST', 'localhost:7233')
ALLOWED_ORIGINS = os.environ.get(
    'CORS_ORIGINS',
    'http://localhost:5173,http://localhost:5174,http://localhost:3000',
).split(',')

app = FastAPI(title='A2UI Workflow Streams Demo')
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=['GET', 'POST', 'OPTIONS'],
    allow_headers=['Content-Type', 'Authorization'],
)

@app.get('/health')
async def health():
    return {'status': 'ok'}

_temporal_client: Client | None = None

# Track active SSE clients per workflow
_client_counts: dict[str, int] = defaultdict(int)


async def get_client() -> Client:
    global _temporal_client
    if _temporal_client is None:
        _temporal_client = await Client.connect(TEMPORAL_HOST)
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
        except asyncio.CancelledError:
            logger.debug('Client disconnected from SSE stream')
            return
        except Exception as e:
            logger.error(f'SSE stream error: {e}')
            yield f'data: {{"error": "{str(e)}"}}\n\n'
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
        except asyncio.CancelledError:
            logger.debug('Client disconnected from SSE stream')
            return
        except Exception as e:
            logger.error(f'SSE stream error: {e}')
            yield f'data: {{"error": "{str(e)}"}}\n\n'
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


# ── AI Concierge ─────────────────────────────────────────────────

class CreateConciergeRequest(BaseModel):
    customer_name: str = Field(default='Guest', max_length=100)

    @property
    def validated_name(self) -> str:
        name = self.customer_name.strip()[:100]
        return name if name else 'Guest'

class ChatMessageRequest(BaseModel):
    text: str = Field(..., max_length=5000)

    @property
    def validated_text(self) -> str:
        return self.text.strip()[:2000]  # 2KB max

@app.post('/api/concierge')
async def create_concierge(body: CreateConciergeRequest):
    client = await get_client()
    workflow_id = f'concierge-{uuid4().hex[:8]}'
    concierge_input = ConciergeInput(customer_name=body.validated_name)
    await client.start_workflow(
        ConciergeWorkflow.run,
        concierge_input,
        id=workflow_id,
        task_queue='order-tracking',
    )
    return {'workflow_id': workflow_id}

@app.post('/api/concierge/{workflow_id}/message')
async def send_chat_message(workflow_id: str, body: ChatMessageRequest, request: Request):
    client_ip = request.client.host if request.client else 'unknown'
    if _check_rate_limit(client_ip):
        raise HTTPException(status_code=429, detail='Rate limit exceeded')

    client = await get_client()
    handle = client.get_workflow_handle(workflow_id)
    await handle.signal(ConciergeWorkflow.user_message, body.validated_text)
    return {'ok': True}

@app.post('/api/concierge/{workflow_id}/signal/{signal_name}')
async def signal_concierge(workflow_id: str, signal_name: str, body: dict | None = None):
    client = await get_client()
    handle = client.get_workflow_handle(workflow_id)
    try:
        if signal_name == 'fast_forward':
            await handle.signal(ConciergeWorkflow.fast_forward)
        elif signal_name == 'user_action':
            await handle.signal(ConciergeWorkflow.user_action, body or {})
        elif signal_name == 'end_session':
            await handle.signal(ConciergeWorkflow.end_session)
        else:
            return {'error': f'Unknown signal: {signal_name}'}, 400
    except Exception as e:
        logger.warning(f'Signal {signal_name} failed for {workflow_id}: {e}')
        return {'error': str(e)}
    return {'ok': True}

class ManagerDecisionRequest(BaseModel):
    decision: str = Field(pattern='^(approved|rejected)$')

@app.post('/api/concierge/{workflow_id}/approve')
async def manager_approval(workflow_id: str, body: ManagerDecisionRequest, request: Request):
    """Manager approves or rejects a high-value order."""
    client_ip = request.client.host if request.client else 'unknown'
    if _check_rate_limit(client_ip):
        raise HTTPException(status_code=429, detail='Rate limit exceeded')

    client = await get_client()
    handle = client.get_workflow_handle(workflow_id)
    await handle.signal(ConciergeWorkflow.manager_decision, body.decision)
    logger.info(f'Manager decision for {workflow_id}: {body.decision}')
    return {'ok': True, 'decision': body.decision}

@app.get('/api/concierge/{workflow_id}/stream')
async def stream_concierge(workflow_id: str, request: Request, from_offset: int = 0):
    client = await get_client()
    ws = WorkflowStreamClient.create(client, workflow_id)
    last_event_id = request.headers.get('last-event-id')
    offset = int(last_event_id) + 1 if last_event_id else from_offset

    async def event_generator():
        _client_counts[workflow_id] += 1
        yield {'event': 'clients', 'data': json.dumps({'count': _client_counts[workflow_id]})}
        try:
            async for item in ws.topic('a2ui', type=dict).subscribe(from_offset=offset):
                yield {'id': str(item.offset), 'data': json.dumps(item.data)}
        except asyncio.CancelledError:
            logger.debug('Client disconnected from SSE stream')
            return
        except Exception as e:
            logger.error(f'SSE stream error: {e}')
            yield f'data: {{"error": "{str(e)}"}}\n\n'
        finally:
            _client_counts[workflow_id] = max(0, _client_counts[workflow_id] - 1)
        yield {'event': 'done', 'data': json.dumps({'reason': 'workflow_completed'})}

    return EventSourceResponse(event_generator())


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
    """Auto-start worker on BFF startup."""
    if worker_manager._external:
        logger.info('BFF starting — worker managed externally')
    else:
        logger.info('BFF starting — auto-starting worker...')
        result = await worker_manager.start()
        logger.info(f'Worker auto-start: {result}')
