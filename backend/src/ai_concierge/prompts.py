"""Agent instruction for the AI Concierge.

With ADK + SendA2uiToClientToolset, the A2UI schema is injected automatically.
This file just provides the agent's role/persona instruction.
"""
from __future__ import annotations

import os


def get_gemini_model() -> str:
    return os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash')
