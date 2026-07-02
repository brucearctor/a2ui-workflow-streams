"""Temporal worker for the Order Tracking workflow."""

from __future__ import annotations

import asyncio

from temporalio.client import Client
from temporalio.worker import Worker

from src.order_tracking.workflows import OrderWorkflow
from src.order_tracking.activities import validate_order, process_payment, assign_driver


async def main():
    client = await Client.connect('localhost:7233')
    worker = Worker(
        client,
        task_queue='order-tracking',
        workflows=[OrderWorkflow],
        activities=[validate_order, process_payment, assign_driver],
    )
    print('Order tracking worker started on task queue: order-tracking')
    await worker.run()


if __name__ == '__main__':
    asyncio.run(main())
