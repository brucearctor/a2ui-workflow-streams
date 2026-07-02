# a2ui-workflow-streams

Durable Generative UI: streaming rich agent interfaces with [A2UI](https://github.com/google/A2UI) and [Temporal Workflow Streams](https://docs.temporal.io/develop/python/libraries/workflow-streams).

## What This Demonstrates

A Temporal Workflow publishes [A2UI](https://github.com/google/A2UI) components (cards, buttons, forms) to a durable Workflow Stream. A stateless FastAPI backend proxies the stream as SSE to a React frontend, which renders the components using `@a2ui/react`.

```
Temporal Workflow ──→ WorkflowStream topic("a2ui") ──→ FastAPI SSE ──→ React A2uiSurface
         │                                                                    │
         └──────────── Signal (cancel, fast-forward) ←── action event ←───────┘
```

### Key Properties

- **Durable UI**: Disconnect and reconnect — the UI rebuilds from the stream's offset
- **Incremental Updates**: Components are sent once; data updates flow via `updateDataModel`
- **Stateless BFF**: Kill and restart the FastAPI server — no state lost
- **Two-Way Actions**: Button clicks become Temporal Signals that drive the workflow forward
- **Cross-Platform**: Same A2UI JSON renders in React, Flutter, Lit, or Angular

## Scenarios

### Order Tracking (Primary)

A food delivery order progresses through 5 stages: Placed → Confirmed → Preparing → Shipped → Delivered. Each stage updates the same A2UI surface with new status indicators, data, and contextual action buttons.

A ⏩ Fast Forward button sends a Temporal Signal to skip timers for demo purposes.

<!-- ### Deployment Pipeline (Coming Soon) -->

## Prerequisites

- Python 3.12+
- Node.js 18+
- [uv](https://docs.astral.sh/uv/)
- [Temporal CLI](https://docs.temporal.io/cli) (`brew install temporal` on macOS)

## Quickstart

```bash
# Terminal 1: Start Temporal dev server
temporal server start-dev

# Terminal 2: Start the worker
cd backend
uv sync
uv run python -m src.order_tracking.worker

# Terminal 3: Start the BFF
cd backend
uv run uvicorn src.shared.server:app --port 8000 --reload

# Terminal 4: Start the frontend
cd frontend-react
npm install
npm run dev
```

Then open http://localhost:5173.

## Architecture

```
┌──────────────────────────────────────────────────┐
│  Temporal Worker                                 │
│  ┌────────────────────────────────────────────┐  │
│  │ OrderWorkflow                              │  │
│  │  stream = WorkflowStream()                 │  │
│  │  ui = stream.topic("a2ui")                 │  │
│  │                                            │  │
│  │  placed ──→ confirmed ──→ preparing        │  │
│  │    │            │            │              │  │
│  │    └── validate_order ── process_payment    │  │
│  │                              │              │  │
│  │  ──→ shipped ──→ delivered                  │  │
│  │        │                                    │  │
│  │        └── assign_driver                    │  │
│  └────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────┘
              │ WorkflowStream (durable)
              ▼
┌──────────────────────────────────────────────────┐
│  FastAPI BFF (stateless)                         │
│  WorkflowStreamClient.subscribe(from_offset=...) │
│  → SSE endpoint: /api/sessions/{id}/stream       │
└──────────────────────────────────────────────────┘
              │ Server-Sent Events
              ▼
┌──────────────────────────────────────────────────┐
│  React Frontend                                  │
│  EventSource → MessageProcessor → A2uiSurface    │
└──────────────────────────────────────────────────┘
```

## Tech Stack

| Layer | Technology |
|---|---|
| Orchestration | Temporal Python SDK (≥1.27.0) |
| Streaming | `temporalio.contrib.workflow_streams` |
| UI Format | [A2UI](https://github.com/google/A2UI) v0.9 |
| BFF | FastAPI + sse-starlette |
| Frontend | React + `@a2ui/react` |

## License

Apache 2.0 — see [LICENSE](LICENSE).
