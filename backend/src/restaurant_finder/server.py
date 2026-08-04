"""A2A Server: Restaurant Finder Agent.

A standalone A2A-protocol-compliant server that discovers nearby restaurants.
Run with: uvicorn src.restaurant_finder.server:app --port 9001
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

# ── Mock Data ────────────────────────────────────────────────────────
# In production, this would call Google Maps Places API, Yelp, etc.

RESTAURANTS = {
    'italian': [
        {'name': 'Bella Napoli', 'rating': 4.8, 'distance': '0.3mi', 'specialty': 'Wood-fired pizza'},
        {'name': 'Trattoria Roma', 'rating': 4.6, 'distance': '0.5mi', 'specialty': 'Fresh pasta'},
    ],
    'japanese': [
        {'name': 'Sakura House', 'rating': 4.9, 'distance': '0.4mi', 'specialty': 'Omakase sushi'},
        {'name': 'Ramen Lab', 'rating': 4.5, 'distance': '0.6mi', 'specialty': 'Tonkotsu ramen'},
    ],
    'mexican': [
        {'name': 'Casa de Tacos', 'rating': 4.7, 'distance': '0.2mi', 'specialty': 'Street tacos'},
    ],
    'default': [
        {'name': 'Durable Eats', 'rating': 4.7, 'distance': '0.1mi', 'specialty': 'Durable comfort food'},
    ],
}


# ── Agent Executor ───────────────────────────────────────────────────

class RestaurantFinderExecutor(AgentExecutor):
    """Handles incoming A2A tasks to find restaurants."""

    async def execute(self, context, event_queue: EventQueue) -> None:
        # Extract user message text
        user_msg = ''
        if context.message and context.message.parts:
            user_msg = get_message_text(context.message).lower()

        # Parse cuisine from the message
        cuisine = 'default'
        for key in RESTAURANTS:
            if key in user_msg:
                cuisine = key
                break

        location = 'downtown'
        results = RESTAURANTS.get(cuisine, RESTAURANTS['default'])

        response = {
            'cuisine': cuisine,
            'location': location,
            'restaurants': results,
        }

        event_queue.enqueue_event(
            new_agent_text_message(json.dumps(response, indent=2))
        )

    async def cancel(self, context, event_queue: EventQueue) -> None:
        pass


# ── Agent Card ───────────────────────────────────────────────────────

AGENT_CARD = AgentCard(
    name='Restaurant Finder',
    description='Discovers nearby restaurants by cuisine and location. '
                'Supports Italian, Japanese, Mexican, and more.',
    url='http://localhost:9001',
    version='1.0.0',
    capabilities=AgentCapabilities(),
    default_input_modes=['text'],
    default_output_modes=['text'],
    skills=[
        AgentSkill(
            id='search_restaurants',
            name='Search Restaurants',
            description='Find restaurants by cuisine type near a location.',
            tags=['food', 'restaurants', 'search', 'dining'],
            examples=[
                'Find Italian restaurants nearby',
                'Search for Japanese food downtown',
            ],
        ),
    ],
)


# ── Starlette App ────────────────────────────────────────────────────

app = A2AStarletteApplication(
    agent_card=AGENT_CARD,
    http_handler=DefaultRequestHandler(
        agent_executor=RestaurantFinderExecutor(),
        task_store=InMemoryTaskStore(),
    ),
)
