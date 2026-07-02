"""Pure functions that build A2UI v0.9 JSON messages (dicts).

Each function returns a list of message dicts ready to be published
to a WorkflowStream topic.

Format reference: A2UI v0.9 specification
- Messages use top-level keys: createSurface, updateComponents, updateDataModel, deleteSurface
- Components use 'component' (not 'type'), children are string IDs (not nested objects)
- Properties (text, label, variant) are direct on the component object
- Data binding uses {"path": "/..."} for dynamic values
- Events use 'action': {'event': {'name': ..., 'context': ...}}
"""

from __future__ import annotations

from src.order_tracking.types import OrderState

CATALOG_ID = 'https://a2ui.org/specification/v0_9/catalogs/basic/catalog.json'
SURFACE_ID = 'order'
VERSION = 'v0.9'

# ---------------------------------------------------------------------------
# Stage indicator helpers
# ---------------------------------------------------------------------------

_STAGE_LABELS = {
    'placed': 'Placed',
    'confirmed': 'Confirmed',
    'preparing': 'Preparing',
    'shipped': 'Shipped',
    'delivered': 'Delivered',
}

_STAGE_IDS = {
    'placed': 'stage_placed',
    'confirmed': 'stage_confirmed',
    'preparing': 'stage_preparing',
    'shipped': 'stage_shipped',
    'delivered': 'stage_delivered',
}


def _stage_text(stage_key: str, active: bool = False) -> str:
    label = _STAGE_LABELS[stage_key]
    icon = '✅' if active else '⬜'
    return f'{icon} {label}'


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def create_order_surface() -> list[dict]:
    """Return a createSurface message."""
    return [
        {
            'version': VERSION,
            'createSurface': {
                'surfaceId': SURFACE_ID,
                'catalogId': CATALOG_ID,
                'sendDataModel': True,
            },
        },
    ]


def build_order_components(state: OrderState) -> list[dict]:
    """Return an updateComponents message with the full component tree.

    Items are generated as explicit components (not templates) since they
    are fixed at order creation and this is more portable across renderers.
    """
    # Generate per-item components
    item_row_ids = []
    item_components: list[dict] = []
    for i, item in enumerate(state.items):
        row_id = f'item_row_{i}'
        name_id = f'item_name_{i}'
        qty_id = f'item_qty_{i}'
        price_id = f'item_price_{i}'
        item_row_ids.append(row_id)
        item_components.extend([
            {
                'id': row_id,
                'component': 'Row',
                'children': [name_id, qty_id, price_id],
                'justify': 'spaceBetween',
            },
            {'id': name_id, 'component': 'Text', 'text': item.name, 'variant': 'body'},
            {'id': qty_id, 'component': 'Text', 'text': f'×{item.qty}', 'variant': 'caption'},
            {'id': price_id, 'component': 'Text', 'text': f'${item.price * item.qty:.2f}', 'variant': 'body'},
        ])

    components = [
        # Root layout
        {'id': 'root', 'component': 'Column', 'children': ['status_card', 'items_card', 'actions']},

        # Status card
        {'id': 'status_card', 'component': 'Card', 'child': 'status_column'},
        {'id': 'status_column', 'component': 'Column', 'children': ['status_header', 'stage_row', 'eta_text']},
        {'id': 'status_header', 'component': 'Text', 'text': {'path': '/title'}, 'variant': 'h3'},
        {'id': 'stage_row', 'component': 'Row', 'children': [
            'stage_placed', 'stage_confirmed', 'stage_preparing', 'stage_shipped', 'stage_delivered',
        ]},
        {'id': 'stage_placed', 'component': 'Text', 'text': _stage_text('placed', active=True), 'variant': 'caption'},
        {'id': 'stage_confirmed', 'component': 'Text', 'text': _stage_text('confirmed'), 'variant': 'caption'},
        {'id': 'stage_preparing', 'component': 'Text', 'text': _stage_text('preparing'), 'variant': 'caption'},
        {'id': 'stage_shipped', 'component': 'Text', 'text': _stage_text('shipped'), 'variant': 'caption'},
        {'id': 'stage_delivered', 'component': 'Text', 'text': _stage_text('delivered'), 'variant': 'caption'},
        {'id': 'eta_text', 'component': 'Text', 'text': {'path': '/eta'}, 'variant': 'body'},

        # Items card — explicit item rows (no template)
        {'id': 'items_card', 'component': 'Card', 'child': 'items_column'},
        {'id': 'items_column', 'component': 'Column', 'children': ['items_header', *item_row_ids, 'divider_1', 'total_text']},
        {'id': 'items_header', 'component': 'Text', 'text': 'Your Items', 'variant': 'h4'},
        *item_components,
        {'id': 'divider_1', 'component': 'Divider'},
        {'id': 'total_text', 'component': 'Text', 'text': f'Total: ${state.total:.2f}', 'variant': 'h4'},

        # Action buttons
        {'id': 'actions', 'component': 'Row', 'children': ['cancel_btn', 'modify_btn']},
        {
            'id': 'cancel_btn',
            'component': 'Button',
            'child': 'cancel_btn_label',
            'variant': 'borderless',
            'action': {
                'event': {
                    'name': 'cancel_order',
                    'context': {'order_id': state.order_id},
                },
            },
        },
        {'id': 'cancel_btn_label', 'component': 'Text', 'text': 'Cancel Order'},
        {
            'id': 'modify_btn',
            'component': 'Button',
            'child': 'modify_btn_label',
            'action': {
                'event': {'name': 'modify_order'},
            },
        },
        {'id': 'modify_btn_label', 'component': 'Text', 'text': 'Modify Order'},
    ]

    return [
        {
            'version': VERSION,
            'updateComponents': {
                'surfaceId': SURFACE_ID,
                'components': components,
            },
        },
    ]


def build_order_data(state: OrderState) -> list[dict]:
    """Return an updateDataModel message with the initial order data."""
    items_data = [
        {
            'name': item.name,
            'qty': f'×{item.qty}',
            'price': f'${item.price * item.qty:.2f}',
        }
        for item in state.items
    ]
    return [
        {
            'version': VERSION,
            'updateDataModel': {
                'surfaceId': SURFACE_ID,
                'value': {
                    'title': f'Order #{state.order_id} — Placed',
                    'order_id': state.order_id,
                    'eta': 'Processing your order...',
                    'items': items_data,
                    'total': f'Total: ${state.total:.2f}',
                },
            },
        },
    ]


def update_stage(stage: str, state: OrderState) -> list[dict]:
    """Return messages for a stage transition.

    Updates the stage indicator, title/eta, and stage-specific components.
    """
    messages: list[dict] = []

    # 1. Update the stage indicator text
    messages.append({
        'version': VERSION,
        'updateComponents': {
            'surfaceId': SURFACE_ID,
            'components': [
                {
                    'id': _STAGE_IDS[stage],
                    'component': 'Text',
                    'text': _stage_text(stage, active=True),
                    'variant': 'caption',
                },
            ],
        },
    })

    # 2. Update title and eta
    eta_map = {
        'confirmed': 'Preparing soon...',
        'preparing': 'Being prepared now',
        'shipped': f'ETA: {state.eta}' if state.eta else 'On the way!',
        'delivered': 'Delivered! 🎉',
    }

    messages.append({
        'version': VERSION,
        'updateDataModel': {
            'surfaceId': SURFACE_ID,
            'value': {
                'title': f'Order #{state.order_id} — {_STAGE_LABELS[stage]}',
                'eta': eta_map.get(stage, 'Processing...'),
            },
        },
    })

    # 3. Stage-specific UI changes
    if stage == 'preparing':
        # Disable modify button
        messages.append({
            'version': VERSION,
            'updateComponents': {
                'surfaceId': SURFACE_ID,
                'components': [
                    {
                        'id': 'modify_btn',
                        'component': 'Button',
                        'child': 'modify_btn_label',
                        'disabled': True,
                        'action': {'event': {'name': 'modify_order'}},
                    },
                ],
            },
        })

    elif stage == 'shipped':
        # Disable cancel button + add tracking info
        messages.append({
            'version': VERSION,
            'updateComponents': {
                'surfaceId': SURFACE_ID,
                'components': [
                    {
                        'id': 'cancel_btn',
                        'component': 'Button',
                        'child': 'cancel_btn_label',
                        'variant': 'borderless',
                        'disabled': True,
                        'action': {
                            'event': {
                                'name': 'cancel_order',
                                'context': {'order_id': {'path': '/order_id'}},
                            },
                        },
                    },
                    # Add tracking row to status card
                    {
                        'id': 'status_column',
                        'component': 'Column',
                        'children': ['status_header', 'stage_row', 'eta_text', 'tracking_row'],
                    },
                    {
                        'id': 'tracking_row',
                        'component': 'Row',
                        'children': ['tracking_text'],
                        'align': 'center',
                    },
                    {
                        'id': 'tracking_text',
                        'component': 'Text',
                        'text': {'path': '/tracking'},
                        'variant': 'body',
                    },
                ],
            },
        })
        messages.append({
            'version': VERSION,
            'updateDataModel': {
                'surfaceId': SURFACE_ID,
                'value': {
                    'tracking': f'🚚 Driver: {state.driver_name} • Tracking: {state.tracking_number}',
                },
            },
        })

    elif stage == 'delivered':
        # Replace action buttons with rate/reorder
        messages.append({
            'version': VERSION,
            'updateComponents': {
                'surfaceId': SURFACE_ID,
                'components': [
                    {'id': 'actions', 'component': 'Row', 'children': ['rate_btn', 'reorder_btn']},
                    {
                        'id': 'rate_btn',
                        'component': 'Button',
                        'child': 'rate_btn_label',
                        'action': {'event': {'name': 'rate_order'}},
                    },
                    {'id': 'rate_btn_label', 'component': 'Text', 'text': '⭐ Rate Order'},
                    {
                        'id': 'reorder_btn',
                        'component': 'Button',
                        'child': 'reorder_btn_label',
                        'variant': 'borderless',
                        'action': {'event': {'name': 'reorder'}},
                    },
                    {'id': 'reorder_btn_label', 'component': 'Text', 'text': '🔄 Reorder'},
                ],
            },
        })

    return messages


def build_cancellation(state: OrderState) -> list[dict]:
    """Return messages for order cancellation."""
    return [
        # Update data
        {
            'version': VERSION,
            'updateDataModel': {
                'surfaceId': SURFACE_ID,
                'value': {
                    'title': f'Order #{state.order_id} — Cancelled',
                    'eta': 'Order has been cancelled. Refund will be processed.',
                },
            },
        },
        # Replace actions with reorder only
        {
            'version': VERSION,
            'updateComponents': {
                'surfaceId': SURFACE_ID,
                'components': [
                    {'id': 'actions', 'component': 'Row', 'children': ['reorder_btn']},
                    {
                        'id': 'reorder_btn',
                        'component': 'Button',
                        'child': 'reorder_btn_label',
                        'action': {'event': {'name': 'reorder'}},
                    },
                    {'id': 'reorder_btn_label', 'component': 'Text', 'text': '🔄 Place New Order'},
                ],
            },
        },
    ]


def build_modification_ack(state: OrderState) -> list[dict]:
    """Return messages acknowledging a modification request.

    Replaces the Modify button with a confirmation notice and adds a
    note below the actions row.
    """
    return [
        {
            'version': VERSION,
            'updateComponents': {
                'surfaceId': SURFACE_ID,
                'components': [
                    # Replace actions: keep cancel, replace modify with ack
                    {
                        'id': 'actions',
                        'component': 'Column',
                        'children': ['action_btns', 'modify_notice'],
                    },
                    {
                        'id': 'action_btns',
                        'component': 'Row',
                        'children': ['cancel_btn', 'modify_btn'],
                    },
                    {
                        'id': 'modify_btn',
                        'component': 'Button',
                        'child': 'modify_btn_label',
                        'disabled': True,
                        'action': {'event': {'name': 'modify_order'}},
                    },
                    {
                        'id': 'modify_btn_label',
                        'component': 'Text',
                        'text': '✏️ Requested',
                    },
                    {
                        'id': 'modify_notice',
                        'component': 'Text',
                        'text': '📝 Modification request received — our team will reach out before your order ships.',
                        'variant': 'caption',
                    },
                ],
            },
        },
    ]

