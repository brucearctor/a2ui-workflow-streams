"""Expense Approval Temporal workflow with multi-surface A2UI."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.contrib.workflow_streams import WorkflowStream

with workflow.unsafe.imports_passed_through():
    from src.approval.types import ApprovalInput, ApprovalState, ApprovalDecision
    from src.approval.a2ui_messages import (
        create_requester_surface, build_requester_components, build_requester_data,
        update_requester_status,
        create_approver_surface, build_approver_components, build_approver_data,
        update_approver_decision,
    )
    from src.approval.activities import validate_expense, process_approval, notify_requester

DEMO_DELAY = timedelta(seconds=8)
PROD_DELAY = timedelta(minutes=30)


@workflow.defn
class ApprovalWorkflow:
    @workflow.init
    def __init__(self, input: ApprovalInput):
        self.stream = WorkflowStream(prior_state=input.stream_state)
        self.requester_ui = self.stream.topic('requester-ui', type=dict)
        self.approver_ui = self.stream.topic('approver-ui', type=dict)
        self.state = ApprovalState(
            request_id=str(workflow.uuid4())[:8].upper(),
            requester=input.requester,
            title=input.title,
            items=input.items,
            total=sum(i.amount for i in input.items),
            justification=input.justification,
        )
        self.delay = DEMO_DELAY if input.demo_mode else PROD_DELAY
        self.decision: ApprovalDecision | None = None
        self.skip_timer = False

    @workflow.signal
    async def fast_forward(self):
        self.skip_timer = True

    @workflow.signal
    async def user_action(self, action: dict):
        name = action.get('name')
        if name == 'approve':
            self.decision = ApprovalDecision(approved=True, note='Approved by reviewer')
        elif name == 'reject':
            self.decision = ApprovalDecision(approved=False, note='Rejected by reviewer')

    @workflow.run
    async def run(self, input: ApprovalInput) -> str:
        # Publish BOTH surfaces
        for msg in create_requester_surface():
            self.requester_ui.publish(msg)
        for msg in build_requester_components(self.state):
            self.requester_ui.publish(msg)
        for msg in build_requester_data(self.state):
            self.requester_ui.publish(msg)

        for msg in create_approver_surface():
            self.approver_ui.publish(msg)
        for msg in build_approver_components(self.state):
            self.approver_ui.publish(msg)
        for msg in build_approver_data(self.state):
            self.approver_ui.publish(msg)

        # Validate expense
        await workflow.execute_activity(
            validate_expense, self.state,
            start_to_close_timeout=timedelta(seconds=30),
        )

        # Move to under_review
        self.state.status = 'under_review'
        for msg in update_requester_status(self.state):
            self.requester_ui.publish(msg)

        # Wait for approval decision (or timeout for demo)
        try:
            await workflow.wait_condition(
                lambda: self.decision is not None or self.skip_timer,
                timeout=self.delay,
            )
        except asyncio.TimeoutError:
            # Auto-approve in demo mode after timeout
            self.decision = ApprovalDecision(approved=True, note='Auto-approved (demo timeout)')

        if self.skip_timer and self.decision is None:
            self.decision = ApprovalDecision(approved=True, note='Auto-approved (fast-forward)')
            self.skip_timer = False

        # Process decision
        if self.decision.approved:
            self.state.status = 'approved'
            self.state.decision_note = self.decision.note
            await workflow.execute_activity(
                process_approval, self.state,
                start_to_close_timeout=timedelta(seconds=30),
            )
        else:
            self.state.status = 'rejected'
            self.state.decision_note = self.decision.note

        # Notify requester
        await workflow.execute_activity(
            notify_requester, self.state,
            start_to_close_timeout=timedelta(seconds=30),
        )

        # Update BOTH surfaces with final state
        for msg in update_requester_status(self.state):
            self.requester_ui.publish(msg)
        for msg in update_approver_decision(self.state):
            self.approver_ui.publish(msg)

        return self.state.status
