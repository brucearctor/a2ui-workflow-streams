"""Temporal worker for Order Tracking + Approval workflows."""

from __future__ import annotations

import asyncio

from temporalio.client import Client
from temporalio.worker import Worker

from src.order_tracking.workflows import OrderWorkflow
from src.order_tracking.activities import validate_order, process_payment, assign_driver
from src.approval.workflows import ApprovalWorkflow
from src.approval.activities import validate_expense, process_approval, notify_requester


async def main():
    client = await Client.connect('localhost:7233')
    worker = Worker(
        client,
        task_queue='order-tracking',
        workflows=[OrderWorkflow, ApprovalWorkflow],
        activities=[
            validate_order, process_payment, assign_driver,
            validate_expense, process_approval, notify_requester,
        ],
    )
    print('Worker started on task queue: order-tracking')
    print('  Workflows: OrderWorkflow, ApprovalWorkflow')
    await worker.run()


if __name__ == '__main__':
    asyncio.run(main())
