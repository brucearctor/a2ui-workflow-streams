"""Types for the AI Concierge scenario."""
from __future__ import annotations
from dataclasses import dataclass, field
from temporalio.contrib.workflow_streams import WorkflowStreamState


@dataclass
class ConciergeInput:
    customer_name: str
    demo_mode: bool = True
    stream_state: WorkflowStreamState | None = None
    # ── Mutable state preserved through continue-as-new ──
    cart: dict[str, dict] | None = None
    pending_messages: list[str] | None = None
    order_started: bool = False
    confirmed_items: list[dict] | None = None
    dietary_checked: bool = False
    message_counter: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    turn_count: int = 0
    tool_call_count: int = 0
    session_history_json: str | None = None
    # ── Approval gate (human-in-the-loop) ──
    approval_required: bool = False
    approval_decision: str | None = None  # 'approved' | 'rejected'
    approval_threshold: float = 100.0
    approval_timeout_seconds: int = 300  # 5 minutes — auto-rejects if no response


@dataclass
class ChatMessage:
    role: str        # 'user' | 'model'
    text: str
    a2ui: list[dict] | None = None

