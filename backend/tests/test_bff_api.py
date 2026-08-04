import pytest
import pytest_asyncio
import httpx
from httpx import ASGITransport
from temporalio.client import Client
from temporalio.worker import Worker

from src.shared.server import app
import src.shared.server as server

@pytest_asyncio.fixture
async def app_client(configured_client: Client, worker: Worker):
    """Provides an httpx client for the FastAPI app, configured with the test Temporal client."""
    # Patch the global client to use the test environment
    server._temporal_client = configured_client
    
    # worker fixture is included so the test environment has an active worker to process requests
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
        
    server._temporal_client = None

@pytest.mark.asyncio
async def test_health(app_client: httpx.AsyncClient):
    response = await app_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

@pytest.mark.asyncio
async def test_start_concierge(app_client: httpx.AsyncClient):
    response = await app_client.post(
        "/api/concierge",
        json={"customer_name": "Test User"}
    )
    assert response.status_code == 200
    data = response.json()
    assert "workflow_id" in data
    assert data["workflow_id"].startswith("concierge-")

@pytest.mark.asyncio
async def test_start_order_session(app_client: httpx.AsyncClient):
    response = await app_client.post(
        "/api/sessions",
        json={
            "customer": "Test User",
            "items": [{"name": "Pizza", "qty": 1, "price": 10.0}]
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert "workflow_id" in data
    assert data["workflow_id"].startswith("order-")

@pytest.mark.asyncio
async def test_worker_status(app_client: httpx.AsyncClient):
    response = await app_client.get("/api/admin/worker-status")
    assert response.status_code == 200
    data = response.json()
    assert "running" in data
    # In test env, no actual worker process is managed by the BFF
    assert isinstance(data["running"], bool)

