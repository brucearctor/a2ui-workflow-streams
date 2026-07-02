"""Order Tracking Temporal workflow with A2UI v0.9 streaming."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.contrib.workflow_streams import WorkflowStream

with workflow.unsafe.imports_passed_through():
    from src.order_tracking.types import OrderInput, OrderState, DriverInfo
    from src.order_tracking.a2ui_messages import (
        create_order_surface,
        build_order_components,
        build_order_data,
        update_stage,
        build_cancellation,
        build_modification_ack,
    )
    from src.order_tracking.activities import validate_order, process_payment, assign_driver

DEMO_DELAY = timedelta(seconds=15)
PROD_DELAY = timedelta(minutes=30)


@workflow.defn
class OrderWorkflow:
    @workflow.init
    def __init__(self, input: OrderInput):
        self.stream = WorkflowStream(prior_state=input.stream_state)
        self.ui = self.stream.topic('a2ui', type=dict)
        self.order = OrderState(
            order_id=str(workflow.uuid4())[:8].upper(),
            customer=input.customer,
            address=input.address,
            items=input.items,
            total=sum(i.price * i.qty for i in input.items),
        )
        self.delay = DEMO_DELAY if input.demo_mode else PROD_DELAY
        self.skip_timer = False
        self.cancel_requested = False

    @workflow.signal
    async def cancel_order(self):
        if self.order.stage in ('placed', 'confirmed', 'preparing'):
            self.cancel_requested = True

    @workflow.signal
    async def fast_forward(self):
        self.skip_timer = True

    @workflow.signal
    async def user_action(self, action: dict):
        name = action.get('name')
        if name == 'cancel_order':
            if self.order.stage in ('placed', 'confirmed', 'preparing'):
                self.cancel_requested = True
        elif name == 'modify_order':
            if self.order.stage in ('placed', 'confirmed'):
                for msg in build_modification_ack(self.order):
                    self.ui.publish(msg)

    @workflow.run
    async def run(self, input: OrderInput) -> str:
        # Publish initial UI
        for msg in create_order_surface():
            self.ui.publish(msg)
        for msg in build_order_components(self.order):
            self.ui.publish(msg)
        for msg in build_order_data(self.order):
            self.ui.publish(msg)

        # Validate + payment
        await workflow.execute_activity(
            validate_order,
            self.order,
            start_to_close_timeout=timedelta(seconds=30),
        )
        await workflow.execute_activity(
            process_payment,
            self.order,
            start_to_close_timeout=timedelta(seconds=30),
        )
        if self.cancel_requested:
            return self._cancel()

        # Confirmed
        await self._wait_or_skip()
        if self.cancel_requested:
            return self._cancel()
        self.order.stage = 'confirmed'
        for msg in update_stage('confirmed', self.order):
            self.ui.publish(msg)

        # Preparing
        await self._wait_or_skip()
        if self.cancel_requested:
            return self._cancel()
        self.order.stage = 'preparing'
        for msg in update_stage('preparing', self.order):
            self.ui.publish(msg)

        # Shipped
        driver: DriverInfo = await workflow.execute_activity(
            assign_driver,
            self.order,
            start_to_close_timeout=timedelta(seconds=30),
        )
        self.order.driver_name = driver.name
        self.order.tracking_number = driver.tracking
        self.order.eta = driver.eta
        await self._wait_or_skip()
        self.order.stage = 'shipped'
        for msg in update_stage('shipped', self.order):
            self.ui.publish(msg)

        # Delivered
        await self._wait_or_skip()
        self.order.stage = 'delivered'
        for msg in update_stage('delivered', self.order):
            self.ui.publish(msg)

        return 'delivered'

    async def _wait_or_skip(self):
        self.skip_timer = False
        try:
            await workflow.wait_condition(
                lambda: self.skip_timer or self.cancel_requested,
                timeout=self.delay,
            )
        except asyncio.TimeoutError:
            pass

    def _cancel(self) -> str:
        self.order.cancelled = True
        for msg in build_cancellation(self.order):
            self.ui.publish(msg)
        return 'cancelled'
