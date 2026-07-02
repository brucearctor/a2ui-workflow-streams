"""Data types for the Order Tracking workflow."""

from __future__ import annotations

from dataclasses import dataclass

from temporalio.contrib.workflow_streams import WorkflowStreamState


STAGES = ['placed', 'confirmed', 'preparing', 'shipped', 'delivered']


@dataclass
class OrderItem:
    name: str
    qty: int
    price: float


@dataclass
class OrderInput:
    customer: str
    address: str
    items: list[OrderItem]
    demo_mode: bool = True
    stream_state: WorkflowStreamState | None = None


@dataclass
class OrderState:
    order_id: str
    customer: str
    address: str
    items: list[OrderItem]
    total: float
    stage: str = 'placed'
    eta: str = ''
    tracking_number: str = ''
    driver_name: str = ''
    cancelled: bool = False


@dataclass
class DriverInfo:
    name: str
    tracking: str
    eta: str


@dataclass
class UserMessage:
    text: str
