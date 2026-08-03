import pytest_asyncio
from temporalio.testing import WorkflowEnvironment
from temporalio.client import Client
from temporalio.worker import Worker
from temporalio.contrib.google_adk_agents import GoogleAdkPlugin

from src.order_tracking.worker import A2uiPassthroughPlugin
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

@pytest_asyncio.fixture(scope="session")
async def temporal_env():
    """Provides a time-skipping Temporal environment for testing."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        yield env

@pytest_asyncio.fixture
async def configured_client(temporal_env: WorkflowEnvironment) -> Client:
    """Provides a Temporal client with ADK and A2UI plugins configured."""
    client = temporal_env.client
    return await Client.connect(
        client.service_client.config.target_host,
        namespace=client.namespace,
        plugins=[GoogleAdkPlugin(), A2uiPassthroughPlugin()],
    )

@pytest_asyncio.fixture
async def worker(configured_client: Client):
    """Provides a Worker running all application workflows and activities."""
    async with Worker(
        configured_client,
        task_queue='order-tracking',
        workflows=[OrderWorkflow, ApprovalWorkflow, ConciergeWorkflow],
        activities=[
            validate_order, process_payment, assign_driver,
            validate_expense, process_approval, notify_requester,
            get_menu, add_to_cart, remove_from_cart, get_cart, confirm_order,
            a2a_find_restaurants, a2a_check_dietary_safety,
        ],
    ) as worker:
        yield worker


def pytest_configure(config):
    config.addinivalue_line("markers", "eval: Agent behavior evaluation tests")
    config.addinivalue_line("markers", "llm: Tests requiring an LLM")
