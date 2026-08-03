from google.adk.agents import LlmAgent
from temporalio import activity

@activity.defn
async def search_restaurants(cuisine: str, location: str = 'downtown') -> dict:
    """Search for nearby restaurants by cuisine and location."""
    # Mock data — in production this would call a real API
    RESTAURANTS = {
        'italian': [
            {'name': 'Bella Napoli', 'rating': 4.8, 'distance': '0.3mi', 'specialty': 'Wood-fired pizza'},
            {'name': 'Trattoria Roma', 'rating': 4.6, 'distance': '0.5mi', 'specialty': 'Fresh pasta'},
        ],
        'japanese': [
            {'name': 'Sakura House', 'rating': 4.9, 'distance': '0.4mi', 'specialty': 'Omakase sushi'},
        ],
        'default': [
            {'name': 'Durable Eats', 'rating': 4.7, 'distance': '0.1mi', 'specialty': 'Durable comfort food'},
        ],
    }
    results = RESTAURANTS.get(cuisine.lower(), RESTAURANTS['default'])
    return {'cuisine': cuisine, 'location': location, 'restaurants': results}
