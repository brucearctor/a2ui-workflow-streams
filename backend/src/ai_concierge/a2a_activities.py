"""A2A Activity wrappers — inter-agent calls as durable Temporal Activities.

These make real HTTP calls to A2A-compliant agent servers when they're running,
with automatic fallback to local mock functions for development convenience.

Architecture:
  Concierge Workflow
    → Temporal Activity (a2a_find_restaurants)
      → HTTP POST to A2A Restaurant Finder server (localhost:9001)
      → OR fallback to local mock if server is not running
"""
# NOTE: Do NOT use `from __future__ import annotations` here — ADK needs
# concrete type annotations for function declaration generation.
import json
import os

from temporalio import activity

# A2A server URLs — configurable via environment
RESTAURANT_FINDER_URL = os.environ.get('A2A_RESTAURANT_FINDER_URL', 'http://localhost:9001')
DIETARY_ADVISOR_URL = os.environ.get('A2A_DIETARY_ADVISOR_URL', 'http://localhost:9002')


async def _a2a_call(server_url: str, message: str) -> dict:
    """Make an A2A protocol call to a remote agent server.

    Uses the A2A SDK client to send a task and wait for completion.
    Falls back to returning None if the server is unreachable.
    """
    try:
        from a2a.client import A2AClient
        from a2a.types import MessageSendParams, Message, Part, TextPart, Role

        client = await A2AClient.get_client_from_agent_card_url(
            f'{server_url}/.well-known/agent.json'
        )
        response = await client.send_message(
            MessageSendParams(
                message=Message(
                    role=Role.user,
                    parts=[Part(root=TextPart(text=message))],
                    messageId='msg-1',
                ),
            )
        )
        # Extract text from the response
        if hasattr(response, 'result'):
            result = response.result
            # Navigate the A2A response structure to get the text
            if hasattr(result, 'artifacts') and result.artifacts:
                for artifact in result.artifacts:
                    if artifact.parts:
                        for part in artifact.parts:
                            if hasattr(part, 'root') and hasattr(part.root, 'text'):
                                return json.loads(part.root.text)
            # Try status message
            if hasattr(result, 'status') and result.status:
                status = result.status
                if hasattr(status, 'message') and status.message:
                    msg = status.message
                    if msg.parts:
                        for part in msg.parts:
                            if hasattr(part, 'root') and hasattr(part.root, 'text'):
                                return json.loads(part.root.text)
        activity.logger.warning(f'A2A response structure unexpected: {type(response)}')
        return None
    except Exception as e:
        activity.logger.info(f'A2A server at {server_url} not reachable ({e}), using local fallback')
        return None


async def _local_find_restaurants(cuisine: str, location: str) -> dict:
    """Local fallback when the A2A Restaurant Finder server isn't running."""
    from src.restaurant_finder.agent import search_restaurants as _search
    return await _search(cuisine, location)


async def _local_check_dietary(items: list[str], restrictions: list[str]) -> dict:
    """Local fallback when the A2A Dietary Advisor server isn't running."""
    from src.dietary_advisor.agent import check_dietary_safety as _check
    return await _check(items, restrictions)


@activity.defn
async def a2a_find_restaurants(cuisine: str, location: str = 'downtown') -> dict:
    """[A2A] Call the Restaurant Finder agent to discover nearby restaurants.

    Makes a real HTTP call to the A2A server when running,
    with automatic fallback to local mock for dev convenience.
    """
    activity.logger.info(f'A2A → RestaurantFinder: cuisine={cuisine}, location={location}')

    # Try real A2A HTTP call first
    result = await _a2a_call(
        RESTAURANT_FINDER_URL,
        json.dumps({'cuisine': cuisine, 'location': location}),
    )

    # Fall back to local if server not running
    if result is None:
        activity.logger.info('A2A fallback → local RestaurantFinder')
        result = await _local_find_restaurants(cuisine, location)

    activity.logger.info(f'A2A ← RestaurantFinder: found {len(result.get("restaurants", []))} restaurants')
    return result


@activity.defn
async def a2a_check_dietary_safety(items: list[str], restrictions: list[str]) -> dict:
    """[A2A] Call the Dietary Advisor agent to check allergy/dietary safety.

    This is the "dramatic" A2A call for the demo — allergy checks are safety-critical,
    making durability essential. Kill the worker during this check and watch
    Temporal ensure the safety verification completes.
    """
    activity.logger.info(f'A2A → DietaryAdvisor: checking {len(items)} items against {restrictions}')

    # Try real A2A HTTP call first
    result = await _a2a_call(
        DIETARY_ADVISOR_URL,
        json.dumps({'items': items, 'restrictions': restrictions}),
    )

    # Fall back to local if server not running
    if result is None:
        activity.logger.info('A2A fallback → local DietaryAdvisor')
        result = await _local_check_dietary(items, restrictions)

    activity.logger.info(f'A2A ← DietaryAdvisor: all_safe={result.get("all_safe")}')
    return result
