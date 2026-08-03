"""ADK business tools for the AI Concierge.

These are pure functions that ADK calls as tools. When running inside a
Temporal workflow, they execute as Activities via `activity_tool()`.

Cart state is managed server-side by the workflow. Tools that modify cart
return results that the workflow uses to update its `self.cart` dict.

NOTE: Do NOT use `from __future__ import annotations` here — ADK needs
concrete type annotations for function declaration generation.
"""

from temporalio import activity

# ── Menu ──────────────────────────────────────────────────────────────

MENU = {
    'Margherita Pizza': {'price': 12.00, 'description': 'Classic tomato, mozzarella, basil'},
    'Pepperoni Pizza': {'price': 14.00, 'description': 'Pepperoni, mozzarella, jalapeños'},
    'Caesar Salad': {'price': 8.50, 'description': 'Romaine, parmesan, croutons, Caesar dressing'},
    'Sparkling Water': {'price': 3.00, 'description': 'San Pellegrino 500ml'},
    'Tiramisu': {'price': 7.50, 'description': 'Espresso-soaked ladyfingers, mascarpone'},
}


def _normalize_item(item_name: str) -> str | None:
    """Case-insensitive fuzzy match for menu item names."""
    if item_name in MENU:
        return item_name
    for menu_item in MENU:
        if menu_item.lower() == item_name.lower():
            return menu_item
    return None


@activity.defn
async def get_menu() -> dict:
    """Get the restaurant menu with all available items, prices, and descriptions."""
    return {
        'restaurant': 'Durable Eats',
        'items': [
            {'name': name, 'price': info['price'], 'description': info['description']}
            for name, info in MENU.items()
        ],
    }


@activity.defn
async def add_to_cart(item_name: str, quantity: int = 1) -> dict:
    """Add an item to the customer's cart.

    Args:
        item_name: The exact menu item name (e.g. 'Margherita Pizza')
        quantity: How many to add (default 1)

    Returns:
        Confirmation with the item added and current price.
    """
    # Input validation
    if not 1 <= quantity <= 99:
        return {'error': f'Invalid quantity {quantity}. Must be between 1 and 99.'}
    if len(item_name) > 200:
        return {'error': 'Item name too long (max 200 characters).'}
        
    normalized = _normalize_item(item_name)
    if not normalized:
        return {'error': f'Item "{item_name}" is not on the menu. Available: {", ".join(MENU.keys())}'}
    price = MENU[normalized]['price']
    return {
        'added': normalized,
        'quantity': quantity,
        'unit_price': price,
        'subtotal': price * quantity,
    }


@activity.defn
async def remove_from_cart(item_name: str) -> dict:
    """Remove one of an item from the customer's cart.

    Args:
        item_name: The item to remove

    Returns:
        Confirmation that the item was removed.
    """
    # Input validation
    if len(item_name) > 200:
        return {'error': 'Item name too long (max 200 characters).'}

    normalized = _normalize_item(item_name) or item_name
    return {'removed': normalized, 'quantity': 1}


@activity.defn
async def get_cart() -> dict:
    """Get the current cart contents and total. Cart is tracked server-side.

    Returns:
        Cart summary with items and total.
    """
    # The workflow intercepts this response and injects real cart data.
    return {'items': [], 'total': 0, 'item_count': 0}


@activity.defn
async def confirm_order(customer: str) -> dict:
    """Confirm the customer's order and prepare it for tracking.

    Args:
        customer: Customer name

    Returns:
        Order confirmation with status.
    """
    # The workflow intercepts this response and injects cart data + total.
    return {
        'status': 'confirmed',
        'customer': customer,
        'message': 'Order confirmed! Your food is being prepared.',
    }
