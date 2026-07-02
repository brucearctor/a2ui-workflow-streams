"""Data types for the Approval workflow."""

from __future__ import annotations

from dataclasses import dataclass

from temporalio.contrib.workflow_streams import WorkflowStreamState

STATUSES = ['submitted', 'under_review', 'approved', 'rejected']


@dataclass
class ExpenseItem:
    description: str
    amount: float
    category: str  # travel, software, equipment, other


@dataclass
class ApprovalInput:
    requester: str
    title: str
    items: list[ExpenseItem]
    justification: str
    demo_mode: bool = True
    stream_state: WorkflowStreamState | None = None


@dataclass
class ApprovalState:
    request_id: str
    requester: str
    title: str
    items: list[ExpenseItem]
    total: float
    justification: str
    status: str = 'submitted'
    reviewer: str = 'Manager'
    decision_note: str = ''


@dataclass
class ApprovalDecision:
    approved: bool
    note: str = ''
