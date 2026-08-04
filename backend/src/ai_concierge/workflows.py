"""ConciergeWorkflow — the heart of the AI Concierge.

Architecture:
    ┌─────────────────────────────────────────────┐
    │ ConciergeWorkflow (Temporal)                │
    │                                             │
    │  Signals ──► pending_messages queue          │
    │                  │                           │
    │                  ▼                           │
    │  Main Loop: wait for message ──► run ADK    │
    │                  │                           │
    │                  ▼                           │
    │  ADK Agent (activity) ──► LLM + tools       │
    │                  │                           │
    │                  ▼                           │
    │  WorkflowStream.publish(A2UI events)        │
    │                  │                           │
    │                  ▼                           │
    │  SSE ──► Browser (any number of clients)    │
    └─────────────────────────────────────────────┘

Key design decisions:
    - Cart is server-side (self.cart dict), not LLM-hallucinated
    - Approval gate uses Temporal wait_condition with timeout
    - Continue-as-new preserves full state via ConciergeInput
    - Streaming is simulated (StreamingMode.NONE + UI chunking)
      due to ADK #6566
"""
from __future__ import annotations

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.contrib.workflow_streams import WorkflowStream

with workflow.unsafe.imports_passed_through():
    from google.adk.agents import RunConfig
    from google.adk.agents.run_config import StreamingMode
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai.types import Content, Part

    from src.ai_concierge.agent import create_concierge_agent
    from src.ai_concierge.tools import MENU
    from src.ai_concierge.types import ConciergeInput
    from src.order_tracking.workflows import OrderWorkflow
    from src.order_tracking.types import OrderInput, OrderItem
    # NOTE: ADK monkey-patch for orphaned transfer_to_agent function_responses
    # is applied in worker.py (module level, outside Temporal sandbox).

DEMO_MESSAGES = [
    # Each message triggers exactly one agent/tool — simple and predictable
    "What's on the menu?",                    # → Menu Advisor, get_menu
    'Add 2 margherita pizzas please',         # → Cart Manager, add_to_cart
    'Also add a Caesar salad',                # → Cart Manager, add_to_cart
    "What's in my cart?",                     # → Cart Manager, get_cart
    'Confirm my order!',                      # → Order Confirmer, confirm_order
    "What's my order status?",                # → Concierge (general)
    'Thanks!',                                # → Concierge (general)
]

CATALOG = 'https://a2ui.org/specification/v0_9/catalogs/basic/catalog.json'
MAX_MESSAGES_BEFORE_COMPACTION = 500


@workflow.defn
class ConciergeWorkflow:
    """AI Concierge — ADK agent running inside a durable Temporal workflow."""

    @workflow.init
    def __init__(self, input: ConciergeInput):
        self.stream = WorkflowStream(prior_state=input.stream_state)
        self.ui = self.stream.topic('a2ui', type=dict)
        self.customer = input.customer_name
        # Signal queue: list instead of single slot to prevent race conditions
        self.pending_messages: list[str] = input.pending_messages or []
        self.session_ended = False
        self.message_counter = input.message_counter
        self.order_started = input.order_started
        self.order_updates: list[str] = []
        self.confirmed_items: list[dict] = input.confirmed_items or []
        # Server-side cart — durable via Temporal, not LLM-hallucinated
        self.cart: dict[str, dict] = input.cart or {}
        # Safety tracking
        self.dietary_checked = input.dietary_checked
        # Token usage tracking
        self.total_tokens = input.total_tokens
        self.total_cost_usd = input.total_cost_usd
        self.turn_count = input.turn_count
        self.tool_call_count = input.tool_call_count
        # Human-in-the-loop approval gate
        self.approval_threshold = input.approval_threshold
        self.approval_required = input.approval_required
        self.approval_decision: str | None = input.approval_decision
        self.approval_timeout = timedelta(seconds=input.approval_timeout_seconds)

    # ── Signals ───────────────────────────────────────────────────────

    @workflow.signal
    async def user_message(self, text: str):
        self.pending_messages.append(text)

    @workflow.signal
    async def user_action(self, action: dict):
        """Handle A2UI button clicks as messages."""
        name = action.get('name') or action.get('event', '')
        if name.startswith('track_order:'):
            return  # handled client-side
        self.pending_messages.append(f'[user clicked: {name}]')

    @workflow.signal
    async def fast_forward(self):
        """Auto-send the next demo message."""
        turn = self.message_counter
        idx = min(turn, len(DEMO_MESSAGES) - 1)
        self.pending_messages.append(DEMO_MESSAGES[idx])

    @workflow.signal
    async def manager_decision(self, decision: str):
        """Manager approves or rejects a pending high-value order."""
        if decision in ('approved', 'rejected'):
            self.approval_decision = decision

    @workflow.signal
    async def end_session(self):
        self.session_ended = True

    # ── Main Loop ─────────────────────────────────────────────────────

    @workflow.run
    async def run(self, input: ConciergeInput) -> str:
        self._create_chat_surface()

        # Create ADK agent and runner.
        # InMemorySessionService is correct here: Temporal replays all Activities
        # deterministically, so ADK session state is rebuilt identically on replay.
        agent = create_concierge_agent()
        session_service = InMemorySessionService()
        runner = Runner(agent=agent, app_name='durable-eats', session_service=session_service)
        session = await session_service.create_session(app_name='durable-eats', user_id=self.customer)

        if input.session_history_json:
            # Replay conversation history into the new session so the
            # LLM retains context across continue-as-new boundaries.
            import json as _json
            from google.adk.events import Event
            try:
                history = _json.loads(input.session_history_json)
                for item in history:
                    event = Event(
                        author=item.get('author', 'user'),
                        content=Content(
                            role=item.get('role', 'user'),
                            parts=[Part(text=item.get('text', ''))],
                        ),
                        invocation_id='history-replay',
                    )
                    await session_service.append_event(
                        session=session, event=event,
                    )
                # Refresh session reference after appending events
                session = await session_service.get_session(
                    app_name='durable-eats',
                    user_id=self.customer,
                    session_id=session.id,
                )
                workflow.logger.info(
                    f'Restored {len(history)} events from session history'
                )
            except Exception as e:
                workflow.logger.warning(
                    f'Failed to restore session history: {e}'
                )

        self._publish_chat('assistant', f'Hi {self.customer}! 👋 I\'m your AI concierge at Durable Eats. What can I get you today?')

        while not self.session_ended:
            msg = await self._wait_for_message()
            if msg is None:
                continue  # timeout — handled order update drip
            if self.session_ended:
                break

            self._publish_chat('user', msg)
            self._set_typing(True)

            await self._process_agent_turn(runner, session, msg)

            # ── Human-in-the-loop: wait for manager approval ──
            if self.approval_required and self.approval_decision is None:
                mins = int(self.approval_timeout.total_seconds() // 60)
                self._publish_chat(
                    'system',
                    f'⏳ *Waiting for manager approval ({mins}m timeout)…*',
                )
                try:
                    await workflow.wait_condition(
                        lambda: self.approval_decision is not None or self.session_ended,
                        timeout=self.approval_timeout,
                    )
                except asyncio.TimeoutError:
                    # Auto-reject on timeout
                    self.approval_decision = 'timeout'
                    self._publish_chat(
                        'system',
                        f'⏰ *Approval timed out after {mins} minutes — order auto-cancelled.*',
                    )
                    self.approval_required = False
                    self._publish_approval_update('rejected')
                    self._publish_trace('approval_resolved', decision='timeout')
                    self.pending_messages.insert(
                        0,
                        '[Manager did not respond in time. The order has been auto-cancelled. '
                        'Let the customer know they can try again.]',
                    )

                if self.approval_decision == 'approved':
                    self._publish_chat('system', '✅ *Manager approved the order!*')
                    self.approval_required = False
                    self._publish_approval_update('approved')
                    self._publish_trace('approval_resolved', decision='approved')
                    # Re-inject so the agent completes confirmation
                    self.pending_messages.insert(0, '[Manager approved the order. Please confirm it now.]')
                elif self.approval_decision == 'rejected':
                    self._publish_chat('system', '❌ *Manager rejected the order.*')
                    self.approval_required = False
                    self._publish_approval_update('rejected')
                    self._publish_trace('approval_resolved', decision='rejected')
                    self.pending_messages.insert(0, '[Manager rejected the order. Let the customer know politely.]')

            # If confirm_order was called, start OrderTracking
            if not self.order_started and self.confirmed_items:
                self.order_started = True
                await self._start_order_tracking()

            # Stream compaction
            if self.message_counter >= MAX_MESSAGES_BEFORE_COMPACTION:
                await self._compact_stream(session)

        return 'session_ended'

    # ── Message Waiting ───────────────────────────────────────────────

    async def _wait_for_message(self) -> str | None:
        """Wait for a user message or drip an order update on timeout."""
        has_updates = len(self.order_updates) > 0
        timeout = timedelta(seconds=15) if has_updates else None

        try:
            await workflow.wait_condition(
                lambda: len(self.pending_messages) > 0 or self.session_ended,
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            if self.order_updates:
                self._publish_chat('assistant', self.order_updates.pop(0))
            return None

        if self.session_ended:
            return None

        return self.pending_messages.pop(0)

    # ── Agent Turn Processing ─────────────────────────────────────────

    async def _process_agent_turn(self, runner: Runner, session, msg: str):
        """Run one agent turn: LLM call → track handoffs → extract text/A2UI."""
        a2ui_messages: list[dict] = []
        response_text = ''
        current_agent = 'concierge'

        # Track turns
        self.turn_count += 1
        tokens_this_turn = 0
        self._publish_trace('turn_start', message=msg[:200], turn=self.turn_count)

        # Pre-allocate streaming message ID
        self.message_counter += 1
        stream_msg_id = f'msg-{self.message_counter}'

        content = Content(role='user', parts=[Part(text=msg)])
        workflow.logger.info(f"Starting ADK runner for message: {msg[:50]}")

        try:
            event_count = 0
            async for event in runner.run_async(
                user_id=self.customer,
                session_id=session.id,
                new_message=content,
                run_config=RunConfig(streaming_mode=StreamingMode.NONE, max_llm_calls=10),
            ):
                event_count += 1
                # Debug: log every event to trace handoff issues
                author = getattr(event, 'author', '?')
                parts_info = []
                if event.content and event.content.parts:
                    for p in event.content.parts:
                        if p.text:
                            parts_info.append(f'text({len(p.text)}ch)')
                        if p.function_call:
                            parts_info.append(f'call({p.function_call.name})')
                        if p.function_response:
                            parts_info.append(f'resp({p.function_response.name})')
                workflow.logger.info(
                    f"ADK event #{event_count}: author={author} parts={parts_info}"
                )
                current_agent, stream_msg_id = self._handle_agent_handoff(
                    event, current_agent, stream_msg_id,
                )

                # Extract token usage from ADK events
                if hasattr(event, 'usage') and event.usage:
                    usage = event.usage
                    tokens = getattr(usage, 'total_tokens', 0) or 0
                    self.total_tokens += tokens
                    tokens_this_turn += tokens
                    # Approximate cost based on Gemini Flash pricing
                    # Input: $0.10/1M tokens, Output: $0.40/1M tokens (blended ~$0.25/1M)
                    self.total_cost_usd += (tokens / 1_000_000) * 0.25
                    self._publish_metrics()

                if event.content and event.content.parts:
                    for part in event.content.parts:
                        # Stream text
                        if part.text:
                            response_text += part.text
                            self._stream_text(stream_msg_id, response_text)

                        # Track function calls
                        if part.function_call:
                            self.tool_call_count += 1
                            stream_msg_id, response_text = self._handle_function_call(
                                part.function_call, stream_msg_id, response_text,
                            )

                        # Process function responses
                        if part.function_response and part.function_response.response:
                            self._handle_function_response(part.function_response)

                            # Extract A2UI JSON
                            a2ui_msgs = self._extract_a2ui(part.function_response.response)
                            a2ui_messages.extend(a2ui_msgs)

            workflow.logger.info(
                f"ADK runner finished: {event_count} events, "
                f"{len(a2ui_messages)} a2ui msgs, text={len(response_text)} chars, "
                f"tokens={self.total_tokens}, tools={self.tool_call_count}"
            )

        except asyncio.CancelledError:
            raise  # Don't swallow Temporal cancellation
        except Exception as e:
            import traceback as _tb
            workflow.logger.error(f"Agent error: {e}\n{''.join(_tb.format_exception(e))}")
            response_text = "I'm sorry, I encountered an issue. Please try again."

        # Finalize
        self._set_typing(False)
        self._publish_trace('turn_end', turn=self.turn_count, tokens_this_turn=tokens_this_turn)
        self._publish_metrics()
        
        if response_text:
            self._finalize_stream(stream_msg_id, response_text)

        for a2ui_msg in a2ui_messages:
            self.ui.publish(a2ui_msg)

    # ── Event Handlers ────────────────────────────────────────────────

    def _handle_agent_handoff(self, event, current_agent: str, stream_msg_id: str) -> tuple[str, str]:
        """Track agent handoffs and publish system messages."""
        if not event.author or event.author == current_agent:
            return current_agent, stream_msg_id

        old_agent = current_agent
        current_agent = event.author
        workflow.logger.info(f"Agent handoff: {old_agent} → {current_agent}")

        agent_labels = {
            'menu_advisor': '📋 Menu Advisor',
            'cart_manager': '🛒 Cart Manager',
            'order_confirmer': '✅ Order Confirmer',
        }
        label = agent_labels.get(current_agent)
        if label:
            self._publish_chat('system', f'*Transferring to {label}…*')
            self._publish_trace('agent_handoff', agent=label)
            self.message_counter += 1
            stream_msg_id = f'msg-{self.message_counter}'

        return current_agent, stream_msg_id

    def _handle_function_call(self, function_call, stream_msg_id: str, response_text: str) -> tuple[str, str]:
        """Process function calls — log A2A calls, track operations."""
        fn_name = function_call.name
        workflow.logger.info(f"  function_call: {fn_name}")

        if fn_name.startswith('a2a_'):
            self._publish_chat('system', f'🔗 *Calling {fn_name.replace("a2a_", "").replace("_", " ").title()} agent…*')
            self._publish_trace('tool_call', tool=fn_name)
            self.tool_call_count += 1
            self.message_counter += 1
            stream_msg_id = f'msg-{self.message_counter}'
            response_text = ''

        return stream_msg_id, response_text

    def _handle_function_response(self, function_response):
        """Process function responses — update cart state, track safety checks."""
        fn_name = function_response.name
        resp = function_response.response
        workflow.logger.info(f"  function_response: {fn_name}")

        if not isinstance(resp, dict):
            return

        # Server-side cart updates
        if fn_name == 'add_to_cart' and 'added' in resp:
            item_name = resp['added']
            qty = resp.get('quantity', 1)
            price = resp.get('unit_price', 0)
            if item_name in self.cart:
                self.cart[item_name]['qty'] += qty
            else:
                self.cart[item_name] = {'name': item_name, 'qty': qty, 'price': price}
            workflow.logger.info(f"  cart updated: {self.cart}")

        elif fn_name == 'remove_from_cart' and 'removed' in resp:
            item_name = resp['removed']
            if item_name in self.cart:
                self.cart[item_name]['qty'] -= 1
                if self.cart[item_name]['qty'] <= 0:
                    del self.cart[item_name]
            workflow.logger.info(f"  cart updated: {self.cart}")

        elif fn_name == 'get_cart':
            # Inject real cart data into the response so the LLM sees it
            cart_items = list(self.cart.values())
            total = sum(item['price'] * item['qty'] for item in cart_items)
            function_response.response = {
                'items': cart_items,
                'total': total,
                'item_count': sum(item['qty'] for item in cart_items),
            }

        elif fn_name == 'confirm_order':
            # ── PROGRAMMATIC SAFETY GUARDRAIL ──
            # Block order confirmation if dietary safety hasn't been checked.
            # This enforces the guardrail in code, not just in the prompt.
            if self.cart and not self.dietary_checked:
                function_response.response = {
                    'status': 'blocked',
                    'reason': 'dietary_check_required',
                    'message': (
                        'SAFETY: Cannot confirm order — dietary safety check has not been completed. '
                        'Please call a2a_check_dietary_safety first to verify all items are safe '
                        'for the customer before confirming.'
                    ),
                }
                workflow.logger.warning('  confirm_order BLOCKED — dietary check not completed')
                self._publish_trace('function_response', function=fn_name, status='blocked')
                return

            items = list(self.cart.values()) if self.cart else resp.get('items', [])
            if items:
                total = sum(item['price'] * item['qty'] for item in items)

                # ── HUMAN-IN-THE-LOOP GATE ──
                # Orders exceeding the threshold require manager approval
                if total > self.approval_threshold and not self.approval_required:
                    self.approval_required = True
                    self.approval_decision = None
                    function_response.response = {
                        'status': 'pending_approval',
                        'total': total,
                        'threshold': self.approval_threshold,
                        'message': (
                            f'Order total ${total:.2f} exceeds ${self.approval_threshold:.2f} limit. '
                            f'Waiting for manager approval before confirming.'
                        ),
                    }
                    self._publish_chat(
                        'system',
                        f'💼 *Order requires manager approval '
                        f'(${total:.2f} exceeds ${self.approval_threshold:.2f} limit)…*',
                    )
                    self._publish_approval_card(items, total)
                    self._publish_trace(
                        'approval_gate', total=total, threshold=self.approval_threshold,
                    )
                    workflow.logger.info(
                        f'  confirm_order GATED — ${total:.2f} > '
                        f'${self.approval_threshold:.2f} threshold'
                    )
                    return  # Don't confirm yet — main loop will wait for signal

                self.confirmed_items = items
                function_response.response = {
                    'status': 'confirmed',
                    'customer': self.customer,
                    'items': items,
                    'total': total,
                    'message': f'Order confirmed! Total: ${total:.2f}. Your food is being prepared.',
                }
                workflow.logger.info(f"  captured {len(items)} confirmed items (${total:.2f})")
                self._publish_trace('function_response', function=fn_name, status='allowed')

        elif fn_name == 'a2a_check_dietary_safety':
            self.dietary_checked = True
            workflow.logger.info("  dietary safety check completed")
            self._publish_trace('function_response', function=fn_name, status='allowed')

    def _extract_a2ui(self, resp) -> list[dict]:
        """Extract A2UI validated JSON from a function response."""
        if not isinstance(resp, dict):
            return []
        a2ui_json = resp.get('a2ui_validated_json')
        if not a2ui_json:
            return []
        if isinstance(a2ui_json, list):
            return a2ui_json
        return [a2ui_json]

    # ── Streaming Helpers ─────────────────────────────────────────────

    def _stream_text(self, msg_id: str, text: str):
        """Publish incremental streaming text update."""
        self.ui.publish({
            'version': 'v0.9',
            'updateDataModel': {
                'surfaceId': 'chat',
                'path': f'/messages/{msg_id}',
                'value': {
                    'role': 'assistant',
                    'text': text,
                    'id': msg_id,
                    'streaming': True,
                },
            },
        })

    def _finalize_stream(self, msg_id: str, text: str):
        """Publish final non-streaming text update (stops cursor animation)."""
        self.ui.publish({
            'version': 'v0.9',
            'updateDataModel': {
                'surfaceId': 'chat',
                'path': f'/messages/{msg_id}',
                'value': {
                    'role': 'assistant',
                    'text': text,
                    'id': msg_id,
                    'streaming': False,
                },
            },
        })

    # ── Chat & Surface Helpers ────────────────────────────────────────

    def _create_chat_surface(self):
        """Create the initial A2UI chat surface."""
        self.ui.publish({
            'version': 'v0.9',
            'createSurface': {'surfaceId': 'chat', 'catalogId': CATALOG},
        })

    def _publish_trace(self, event_type: str, **data):
        """Publish a structured trace event for the Dev Mode panel."""
        if not hasattr(self, '_trace_seq'):
            self._trace_seq = 0
        self._trace_seq += 1
        trace_id = f'trace-{self._trace_seq}'
        self.ui.publish({
            'updateDataModel': {
                'path': f'/trace/{trace_id}',
                'value': {
                    'id': trace_id,
                    'type': event_type,
                    'timestamp': workflow.time(),
                    **data,
                },
            }
        })

    def _publish_metrics(self):
        """Publish cumulative metrics for the Dev Mode panel."""
        self.ui.publish({
            'updateDataModel': {
                'path': '/metrics',
                'value': {
                    'total_tokens': self.total_tokens,
                    'total_cost_usd': round(self.total_cost_usd, 6),
                    'turn_count': self.turn_count,
                    'tool_call_count': self.tool_call_count,
                },
            }
        })

    def _publish_approval_card(self, items: list[dict], total: float):
        """Publish A2UI approval data for the manager approval banner."""
        item_summary = ', '.join(
            f"{i['name']} ×{i['qty']}" for i in items
        )
        self.ui.publish({
            'updateDataModel': {
                'path': '/approval',
                'value': {
                    'status': 'pending',
                    'total': total,
                    'threshold': self.approval_threshold,
                    'items': item_summary,
                    'customer': self.customer,
                },
            },
        })

    def _publish_approval_update(self, decision: str):
        """Update the approval banner status after manager decision."""
        self.ui.publish({
            'updateDataModel': {
                'path': '/approval',
                'value': {
                    'status': decision,
                    'customer': self.customer,
                },
            },
        })

    def _publish_chat(self, role: str, text: str):
        """Publish a chat message as a data model update."""
        self.message_counter += 1
        msg_id = f'msg-{self.message_counter}'
        self.ui.publish({
            'version': 'v0.9',
            'updateDataModel': {
                'surfaceId': 'chat',
                'path': f'/messages/{msg_id}',
                'value': {'role': role, 'text': text, 'id': msg_id},
            },
        })

    def _set_typing(self, typing: bool):
        """Set the typing indicator."""
        self.ui.publish({
            'version': 'v0.9',
            'updateDataModel': {
                'surfaceId': 'chat',
                'path': '/typing',
                'value': typing,
            },
        })

    # ── Order Tracking ────────────────────────────────────────────────

    async def _start_order_tracking(self):
        """Start a real OrderTracking workflow as a child workflow."""
        items = self.confirmed_items if self.confirmed_items else [
            {'name': 'Margherita Pizza', 'qty': 1, 'price': 12.0},
        ]

        order_items = [OrderItem(**item) for item in items]
        order_input = OrderInput(
            customer=self.customer,
            address='123 Demo Street',
            items=order_items,
        )
        order_wf_id = f'order-{workflow.uuid4().hex[:8]}'
        # Use child workflow instead of activity — preserves parent-child
        # relationship, cancellation propagation, and avoids creating
        # a redundant Temporal client inside an activity.
        await workflow.start_child_workflow(
            OrderWorkflow.run,
            order_input,
            id=order_wf_id,
            task_queue='order-tracking',
        )

        total = sum(item.get('price', 0) * item.get('qty', 1) for item in items)
        item_summary = ', '.join(
            f"{item.get('qty', 1)}× {item.get('name', '?')}"
            for item in items
        )
        self._publish_chat(
            'assistant',
            f'🚚 Your order is live! ({item_summary} — ${total:.2f})',
        )

        # A2UI tracking card
        track_sid = f'track-{order_wf_id}'
        self.ui.publish({
            'version': 'v0.9',
            'createSurface': {'surfaceId': track_sid, 'catalogId': CATALOG},
        })
        self.ui.publish({
            'version': 'v0.9',
            'updateComponents': {
                'surfaceId': track_sid,
                'components': [
                    {'id': 'root', 'component': 'Card', 'child': 'track_col'},
                    {'id': 'track_col', 'component': 'Column', 'children': [
                        'track_icon', 'track_title', 'track_btn',
                    ]},
                    {'id': 'track_icon', 'component': 'Text', 'text': '🚚', 'textStyle': {'fontSize': 36}},
                    {'id': 'track_title', 'component': 'Text', 'text': 'Order is Live!',
                     'textStyle': {'fontWeight': 'bold', 'fontSize': 18}},
                    {'id': 'track_btn', 'component': 'Button', 'child': 'track_btn_label',
                     'action': {'event': {'name': f'track_order:{order_wf_id}'}}},
                    {'id': 'track_btn_label', 'component': 'Text', 'text': '📦 Track Your Order →'},
                ],
            },
        })

        self.order_updates = [
            '📋 Order confirmed! Payment processed.',
            '👨‍🍳 Your food is being prepared...',
            '🚚 Out for delivery! ETA 15 min.',
            f'✅ Delivered! Enjoy your meal, {self.customer}! 🎉',
        ]

    # ── Stream Compaction ─────────────────────────────────────────────

    async def _compact_stream(self, session):
        """Compact stream and continue-as-new to prevent unbounded growth.

        All mutable state is passed through ConciergeInput so it survives
        the continue-as-new boundary.
        """
        # Serialize conversation history for the LLM to retain context.
        # We store lightweight {author, role, text} dicts — enough for the
        # LLM to understand prior conversation but small enough for Temporal
        # payload limits (~2MB). We keep the last 50 events max.
        import json as _json
        try:
            events_data = []
            for e in (session.events or []):
                if e.content and e.content.parts:
                    text = ''.join(
                        p.text or '' for p in e.content.parts if p.text
                    )
                    if text.strip():
                        events_data.append({
                            'author': e.author or 'unknown',
                            'role': e.content.role or 'user',
                            'text': text[:2000],  # Truncate very long texts
                        })
            # Keep last 50 events to stay within payload limits
            events_data = events_data[-50:]
            session_history_json = _json.dumps(events_data)
            workflow.logger.info(
                f'Serialized {len(events_data)} events '
                f'({len(session_history_json)} bytes) for CAN'
            )
        except Exception as e:
            workflow.logger.warning(f'Failed to serialize session history: {e}')
            session_history_json = None

        workflow.logger.info(
            f"Stream compaction: {self.message_counter} messages, "
            f"continuing as new"
        )
        self._publish_chat(
            'system',
            '🔄 *Session compacted — conversation history preserved.*',
        )
        self.stream.continue_as_new(
            build_args=lambda state: [ConciergeInput(
                customer_name=self.customer,
                stream_state=state,
                cart=self.cart,
                pending_messages=self.pending_messages,
                order_started=self.order_started,
                confirmed_items=self.confirmed_items,
                dietary_checked=self.dietary_checked,
                message_counter=self.message_counter,
                total_tokens=self.total_tokens,
                total_cost_usd=self.total_cost_usd,
                turn_count=self.turn_count,
                tool_call_count=self.tool_call_count,
                session_history_json=session_history_json,
                approval_required=self.approval_required,
                approval_decision=self.approval_decision,
                approval_threshold=self.approval_threshold,
                approval_timeout_seconds=int(self.approval_timeout.total_seconds()),
            )],
        )
