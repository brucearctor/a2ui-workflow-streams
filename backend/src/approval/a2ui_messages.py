"""Pure functions that build A2UI v0.9 JSON messages for the Approval workflow.

This module produces messages for TWO surfaces:
  - requester-ui: the expense submitter sees status + line items
  - approver-ui:  the manager sees details + approve/reject buttons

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

from src.approval.types import ApprovalState

VERSION = 'v0.9'
CATALOG_ID = 'https://a2ui.org/specification/v0_9/catalogs/basic/catalog.json'
REQUESTER_SURFACE = 'requester'
APPROVER_SURFACE = 'approver'


# ---------------------------------------------------------------------------
# Status helpers
# ---------------------------------------------------------------------------

def _status_text(status: str) -> str:
    if status in ('submitted', 'under_review'):
        return '🟡 Pending Review'
    elif status == 'approved':
        return '🟢 Approved'
    elif status == 'rejected':
        return '🔴 Rejected'
    return status


# ===========================================================================
# Requester Surface
# ===========================================================================

def create_requester_surface() -> list[dict]:
    """Return a createSurface message for the requester surface."""
    return [
        {
            'version': VERSION,
            'createSurface': {
                'surfaceId': REQUESTER_SURFACE,
                'catalogId': CATALOG_ID,
                'sendDataModel': True,
            },
        },
    ]


def build_requester_components(state: ApprovalState) -> list[dict]:
    """Return an updateComponents message for the requester surface.

    Layout:
      root Column -> [status_card, items_card]
        status_card -> Card > status_column [status_header, status_badge, submitted_by]
        items_card  -> Card > items_column  [items_header, ...item_rows, divider, total, justification]
    """
    # Generate per-item components
    item_row_ids: list[str] = []
    item_components: list[dict] = []
    for i, item in enumerate(state.items):
        row_id = f'req_item_row_{i}'
        desc_id = f'req_item_desc_{i}'
        cat_id = f'req_item_cat_{i}'
        amount_id = f'req_item_amount_{i}'
        item_row_ids.append(row_id)
        item_components.extend([
            {
                'id': row_id,
                'component': 'Row',
                'children': [desc_id, cat_id, amount_id],
                'justify': 'spaceBetween',
            },
            {'id': desc_id, 'component': 'Text', 'text': item.description, 'variant': 'body'},
            {'id': cat_id, 'component': 'Text', 'text': item.category, 'variant': 'caption'},
            {'id': amount_id, 'component': 'Text', 'text': f'${item.amount:.2f}', 'variant': 'body'},
        ])

    components = [
        # Root layout
        {'id': 'root', 'component': 'Column', 'children': ['status_card', 'items_card']},

        # Status card
        {'id': 'status_card', 'component': 'Card', 'child': 'status_column'},
        {'id': 'status_column', 'component': 'Column', 'children': ['status_header', 'status_badge', 'submitted_by']},
        {'id': 'status_header', 'component': 'Text', 'text': {'path': '/title'}, 'variant': 'h3'},
        {'id': 'status_badge', 'component': 'Text', 'text': {'path': '/status_text'}, 'variant': 'body'},
        {'id': 'submitted_by', 'component': 'Text', 'text': {'path': '/submitted_by'}, 'variant': 'caption'},

        # Items card
        {'id': 'items_card', 'component': 'Card', 'child': 'items_column'},
        {
            'id': 'items_column',
            'component': 'Column',
            'children': [
                'items_header',
                *item_row_ids,
                'divider_1',
                'total_text',
                'justification_header',
                'justification_text',
            ],
        },
        {'id': 'items_header', 'component': 'Text', 'text': 'Expense Items', 'variant': 'h4'},
        *item_components,
        {'id': 'divider_1', 'component': 'Divider'},
        {'id': 'total_text', 'component': 'Text', 'text': {'path': '/total'}, 'variant': 'h4'},
        {'id': 'justification_header', 'component': 'Text', 'text': 'Justification', 'variant': 'caption'},
        {'id': 'justification_text', 'component': 'Text', 'text': {'path': '/justification'}, 'variant': 'body'},
    ]

    return [
        {
            'version': VERSION,
            'updateComponents': {
                'surfaceId': REQUESTER_SURFACE,
                'components': components,
            },
        },
    ]


def build_requester_data(state: ApprovalState) -> list[dict]:
    """Return an updateDataModel message with the initial requester data."""
    items_data = [
        {
            'description': item.description,
            'amount': f'${item.amount:.2f}',
            'category': item.category,
        }
        for item in state.items
    ]
    return [
        {
            'version': VERSION,
            'updateDataModel': {
                'surfaceId': REQUESTER_SURFACE,
                'value': {
                    'title': f'Expense #{state.request_id} — {state.title}',
                    'status_text': _status_text(state.status),
                    'submitted_by': f'Submitted by {state.requester}',
                    'total': f'Total: ${state.total:.2f}',
                    'justification': state.justification,
                    'items': items_data,
                },
            },
        },
    ]


def update_requester_status(state: ApprovalState) -> list[dict]:
    """Return an updateDataModel message to refresh status_text and title."""
    return [
        {
            'version': VERSION,
            'updateDataModel': {
                'surfaceId': REQUESTER_SURFACE,
                'value': {
                    'title': f'Expense #{state.request_id} — {state.title}',
                    'status_text': _status_text(state.status),
                },
            },
        },
    ]


# ===========================================================================
# Approver Surface
# ===========================================================================

def create_approver_surface() -> list[dict]:
    """Return a createSurface message for the approver surface."""
    return [
        {
            'version': VERSION,
            'createSurface': {
                'surfaceId': APPROVER_SURFACE,
                'catalogId': CATALOG_ID,
                'sendDataModel': True,
            },
        },
    ]


def build_approver_components(state: ApprovalState) -> list[dict]:
    """Return an updateComponents message for the approver surface.

    Layout:
      root Column -> [request_card, items_card, actions]
        request_card -> Card > request_column [request_header, requester_info, justification_section]
        items_card   -> Card > appr_items_column [items_header, ...item_rows, divider, total]
        actions      -> Row [approve_btn, reject_btn]
    """
    # Generate per-item components
    item_row_ids: list[str] = []
    item_components: list[dict] = []
    for i, item in enumerate(state.items):
        row_id = f'appr_item_row_{i}'
        desc_id = f'appr_item_desc_{i}'
        cat_id = f'appr_item_cat_{i}'
        amount_id = f'appr_item_amount_{i}'
        item_row_ids.append(row_id)
        item_components.extend([
            {
                'id': row_id,
                'component': 'Row',
                'children': [desc_id, cat_id, amount_id],
                'justify': 'spaceBetween',
            },
            {'id': desc_id, 'component': 'Text', 'text': item.description, 'variant': 'body'},
            {'id': cat_id, 'component': 'Text', 'text': item.category, 'variant': 'caption'},
            {'id': amount_id, 'component': 'Text', 'text': f'${item.amount:.2f}', 'variant': 'body'},
        ])

    components = [
        # Root layout
        {'id': 'root', 'component': 'Column', 'children': ['request_card', 'items_card', 'actions']},

        # Request card
        {'id': 'request_card', 'component': 'Card', 'child': 'request_column'},
        {
            'id': 'request_column',
            'component': 'Column',
            'children': ['request_header', 'requester_info', 'justification_section'],
        },
        {'id': 'request_header', 'component': 'Text', 'text': {'path': '/title'}, 'variant': 'h3'},
        {'id': 'requester_info', 'component': 'Text', 'text': {'path': '/requester_info'}, 'variant': 'body'},
        {
            'id': 'justification_section',
            'component': 'Column',
            'children': ['just_label', 'just_text'],
        },
        {'id': 'just_label', 'component': 'Text', 'text': 'Justification', 'variant': 'caption'},
        {'id': 'just_text', 'component': 'Text', 'text': {'path': '/justification'}, 'variant': 'body'},

        # Items card
        {'id': 'items_card', 'component': 'Card', 'child': 'appr_items_column'},
        {
            'id': 'appr_items_column',
            'component': 'Column',
            'children': [
                'appr_items_header',
                *item_row_ids,
                'appr_divider',
                'appr_total_text',
            ],
        },
        {'id': 'appr_items_header', 'component': 'Text', 'text': 'Expense Items', 'variant': 'h4'},
        *item_components,
        {'id': 'appr_divider', 'component': 'Divider'},
        {'id': 'appr_total_text', 'component': 'Text', 'text': {'path': '/total'}, 'variant': 'h4'},

        # Action buttons
        {'id': 'actions', 'component': 'Row', 'children': ['approve_btn', 'reject_btn']},
        {
            'id': 'approve_btn',
            'component': 'Button',
            'child': 'approve_btn_label',
            'action': {
                'event': {'name': 'approve'},
            },
        },
        {'id': 'approve_btn_label', 'component': 'Text', 'text': '✅ Approve'},
        {
            'id': 'reject_btn',
            'component': 'Button',
            'child': 'reject_btn_label',
            'variant': 'borderless',
            'action': {
                'event': {'name': 'reject'},
            },
        },
        {'id': 'reject_btn_label', 'component': 'Text', 'text': '❌ Reject'},
    ]

    return [
        {
            'version': VERSION,
            'updateComponents': {
                'surfaceId': APPROVER_SURFACE,
                'components': components,
            },
        },
    ]


def build_approver_data(state: ApprovalState) -> list[dict]:
    """Return an updateDataModel message with the initial approver data."""
    items_data = [
        {
            'description': item.description,
            'amount': f'${item.amount:.2f}',
            'category': item.category,
        }
        for item in state.items
    ]
    return [
        {
            'version': VERSION,
            'updateDataModel': {
                'surfaceId': APPROVER_SURFACE,
                'value': {
                    'title': f'Expense #{state.request_id} — {state.title}',
                    'requester_info': f'Submitted by: {state.requester}',
                    'justification': state.justification,
                    'total': f'Total: ${state.total:.2f}',
                    'items': items_data,
                },
            },
        },
    ]


def update_approver_decision(state: ApprovalState) -> list[dict]:
    """Return messages replacing the approve/reject buttons with a decision summary.

    Also updates the title in the data model.
    """
    if state.status == 'approved':
        decision_text = '✅ Approved'
    else:
        decision_text = '❌ Rejected'

    return [
        # Replace actions row with decision summary
        {
            'version': VERSION,
            'updateComponents': {
                'surfaceId': APPROVER_SURFACE,
                'components': [
                    {
                        'id': 'actions',
                        'component': 'Column',
                        'children': ['decision_summary'],
                    },
                    {
                        'id': 'decision_summary',
                        'component': 'Column',
                        'children': ['decision_text', 'decision_note'],
                    },
                    {
                        'id': 'decision_text',
                        'component': 'Text',
                        'text': decision_text,
                        'variant': 'h4',
                    },
                    {
                        'id': 'decision_note',
                        'component': 'Text',
                        'text': state.decision_note,
                        'variant': 'caption',
                    },
                ],
            },
        },
        # Update title
        {
            'version': VERSION,
            'updateDataModel': {
                'surfaceId': APPROVER_SURFACE,
                'value': {
                    'title': f'Expense #{state.request_id} — {state.title} ({decision_text})',
                },
            },
        },
    ]
