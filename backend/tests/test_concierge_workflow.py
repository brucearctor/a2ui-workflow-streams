import asyncio
from uuid import uuid4

import pytest
from temporalio.client import Client
from temporalio.worker import Worker
from temporalio.contrib.workflow_streams import WorkflowStreamClient

from src.ai_concierge.workflows import ConciergeWorkflow
from src.ai_concierge.types import ConciergeInput

TASK_QUEUE = 'order-tracking'

@pytest.mark.asyncio
@pytest.mark.llm
async def test_concierge_workflow_stream(configured_client: Client, worker: Worker):
    """Test Concierge workflow with AI responses using real LLM."""
    client = configured_client
    workflow_id = f'test-concierge-{uuid4().hex[:8]}'
    input_data = ConciergeInput(customer_name="Test User")

    messages: list[dict] = []

    async def _collect_stream():
        """Subscribe and collect messages until timeout."""
        stream_client = WorkflowStreamClient.create(client, workflow_id)
        try:
            async with asyncio.timeout(30):
                async for item in stream_client.subscribe('a2ui', result_type=dict):
                    messages.append(item.data)
        except (TimeoutError, Exception):
            pass

    handle = await client.start_workflow(
        ConciergeWorkflow.run,
        input_data,
        id=workflow_id,
        task_queue=TASK_QUEUE,
    )

    # Start collecting stream messages concurrently
    collector = asyncio.create_task(_collect_stream())
    await asyncio.sleep(1.0)

    # Let the LLM generate the first message
    await handle.signal(ConciergeWorkflow.fast_forward)
    await asyncio.sleep(2.0)
    
    # Send a message to the concierge
    await handle.signal(ConciergeWorkflow.user_message, "Hi, I would like to order food.")
    await asyncio.sleep(1.0)
    await handle.signal(ConciergeWorkflow.fast_forward)
    
    # Wait for response processing
    await asyncio.sleep(5.0)

    # Cancel the collector
    collector.cancel()
    try:
        await collector
    except asyncio.CancelledError:
        pass
        
    # Clean up workflow
    try:
        await handle.signal(ConciergeWorkflow.end_session)
        await handle.result()
    except Exception:
        pass

    # Verify we got the expected message types
    message_types = set()
    for msg in messages:
        for key in ('createSurface', 'updateComponents', 'updateDataModel', 'deleteSurface'):
            if key in msg:
                message_types.add(key)

    assert 'createSurface' in message_types, (
        f'Expected createSurface in messages. Got types: {message_types}'
    )
    # The concierge uses updateDataModel for chat messages (greeting, responses)
    assert 'updateDataModel' in message_types, (
        f'Expected updateDataModel (chat messages) in messages. Got types: {message_types}'
    )

    # Verify at least one chat message exists
    chat_msgs = [
        m for m in messages
        if 'updateDataModel' in m
        and m.get('updateDataModel', {}).get('path', '').startswith('/messages/')
    ]
    assert len(chat_msgs) >= 1, (
        f'Expected at least 1 chat message, got {len(chat_msgs)}'
    )

