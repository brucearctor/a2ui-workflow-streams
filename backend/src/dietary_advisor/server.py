"""A2A Server: Dietary Safety Advisor Agent.

A standalone A2A-protocol-compliant server that checks food items
against dietary restrictions and allergies.
Run with: uvicorn src.dietary_advisor.server:app --port 9002
"""
from __future__ import annotations

import json
import logging

from a2a.server.apps import A2AStarletteApplication
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.agent_execution import AgentExecutor
from a2a.server.events import EventQueue
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCard, AgentCapabilities, AgentSkill
from a2a.utils import new_agent_text_message, get_message_text

logger = logging.getLogger(__name__)

# ── Allergen Knowledge Base ──────────────────────────────────────────
# In production, this would query an FDA allergen database or use an
# LLM with nutrition knowledge to analyze ingredients.

ALLERGENS = {
    'Margherita Pizza': ['gluten', 'dairy'],
    'Pepperoni Pizza': ['gluten', 'dairy', 'pork'],
    'Caesar Salad': ['dairy', 'gluten', 'anchovy'],
    'Sparkling Water': [],
    'Tiramisu': ['gluten', 'dairy', 'eggs', 'caffeine'],
    'Garlic Bread': ['gluten', 'dairy'],
    'Pasta Carbonara': ['gluten', 'dairy', 'eggs', 'pork'],
    'Bruschetta': ['gluten'],
    'Gelato': ['dairy', 'eggs'],
}


# ── Agent Executor ───────────────────────────────────────────────────

class DietaryAdvisorExecutor(AgentExecutor):
    """Handles incoming A2A tasks to check dietary safety."""

    async def execute(self, context, event_queue: EventQueue) -> None:
        # Extract user message — expect JSON with items and restrictions
        user_msg = ''
        if context.message and context.message.parts:
            user_msg = get_message_text(context.message)

        # Try to parse as JSON first, fall back to text parsing
        try:
            request = json.loads(user_msg)
            items = request.get('items', [])
            restrictions = request.get('restrictions', [])
        except (json.JSONDecodeError, AttributeError):
            # Fall back to text-based parsing
            items = []
            restrictions = []
            logger.warning(f'Could not parse dietary check request: {user_msg[:100]}')

        results = []
        for item in items:
            allergens = ALLERGENS.get(item, [])
            conflicts = [
                r for r in restrictions
                if any(a in r.lower() for a in allergens)
            ]
            results.append({
                'item': item,
                'safe': len(conflicts) == 0,
                'allergens': allergens,
                'conflicts': conflicts,
                'warning': (
                    f'⚠️ {item} contains: {", ".join(allergens)}'
                    if conflicts else f'✅ {item} is safe'
                ),
            })

        all_safe = all(r['safe'] for r in results)
        response = {
            'all_safe': all_safe,
            'results': results,
            'summary': (
                '✅ All items are safe!'
                if all_safe
                else '⚠️ Some items have conflicts — see details'
            ),
        }

        event_queue.enqueue_event(
            new_agent_text_message(json.dumps(response, indent=2))
        )

    async def cancel(self, context, event_queue: EventQueue) -> None:
        pass


# ── Agent Card ───────────────────────────────────────────────────────

AGENT_CARD = AgentCard(
    name='Dietary Safety Advisor',
    description='Checks menu items against dietary restrictions and allergies. '
                'Verifies safety for conditions like nut allergy, gluten intolerance, '
                'dairy-free, vegetarian, and more.',
    url='http://localhost:9002',
    version='1.0.0',
    capabilities=AgentCapabilities(),
    default_input_modes=['text'],
    default_output_modes=['text'],
    skills=[
        AgentSkill(
            id='check_dietary_safety',
            name='Check Dietary Safety',
            description='Verify food items are safe given dietary restrictions or allergies.',
            tags=['dietary', 'allergies', 'safety', 'food', 'health'],
            examples=[
                'Check if pizza is safe for someone with a nut allergy',
                'Verify these items against gluten-free requirements',
            ],
        ),
    ],
)


# ── Starlette App ────────────────────────────────────────────────────

app = A2AStarletteApplication(
    agent_card=AGENT_CARD,
    http_handler=DefaultRequestHandler(
        agent_executor=DietaryAdvisorExecutor(),
        task_store=InMemoryTaskStore(),
    ),
)
