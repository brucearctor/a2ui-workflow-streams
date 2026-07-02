"""Simulated activities for the Approval workflow."""

from __future__ import annotations

import asyncio

from temporalio import activity

from src.approval.types import ApprovalState


@activity.defn
async def validate_expense(state: ApprovalState) -> bool:
    activity.heartbeat()
    await asyncio.sleep(1)
    return state.total < 10000  # policy limit


@activity.defn
async def process_approval(state: ApprovalState) -> str:
    activity.heartbeat()
    await asyncio.sleep(1)
    return f'EXP-{state.request_id}'


@activity.defn
async def notify_requester(state: ApprovalState) -> bool:
    activity.heartbeat()
    await asyncio.sleep(0.5)
    return True
