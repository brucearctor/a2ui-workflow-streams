"""Simulated activities for the Order Tracking workflow."""

from __future__ import annotations

import asyncio
import uuid

from temporalio import activity

from src.order_tracking.types import DriverInfo, OrderState


@activity.defn
async def validate_order(order: OrderState) -> bool:
    """Validate the order (simulated — always passes)."""
    activity.logger.info('Validating order %s for %s', order.order_id, order.customer)
    await asyncio.sleep(1)
    activity.heartbeat()
    return True


@activity.defn
async def process_payment(order: OrderState) -> str:
    """Process payment (simulated — returns a fake payment ID)."""
    activity.logger.info('Processing payment for order %s', order.order_id)
    await asyncio.sleep(1)
    activity.heartbeat()
    payment_id = f'PAY-{uuid.uuid4().hex[:8].upper()}'
    activity.logger.info('Payment %s processed for order %s', payment_id, order.order_id)
    return payment_id


@activity.defn
async def assign_driver(order: OrderState) -> DriverInfo:
    """Assign a delivery driver (simulated)."""
    activity.logger.info('Assigning driver for order %s', order.order_id)
    await asyncio.sleep(1)
    activity.heartbeat()
    driver = DriverInfo(name='Maria', tracking='TRK-7829', eta='15 min')
    activity.logger.info('Driver %s assigned to order %s', driver.name, order.order_id)
    return driver
