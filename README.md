# Durable Generative UI

**Your UI is a projection of workflow state — durable, recoverable, and alive across devices and crashes.**

Streaming rich agent interfaces with [A2UI](https://github.com/google/A2UI) and [Temporal Workflow Streams](https://docs.temporal.io/develop/python/libraries/workflow-streams).

<!-- TODO: Replace with actual recording
![Demo](docs/demo.gif)
-->

## The Problem

Traditional UI state lives in the browser. Refresh the page? **Gone.** Server restart? **Gone.** Two tabs? **Out of sync.** LLM-generated UI? **No audit trail.**

This demo proves a different model: the UI is a **durable stream of incremental updates** published by a Temporal Workflow. Any client can connect (or reconnect) at any time and reconstruct the full UI from the stream. The workflow is the single source of truth.

## 30-Second Quickstart

```bash
git clone https://github.com/temporalio/a2ui-workflow-streams.git
cd a2ui-workflow-streams

# Option A: Nix (recommended — zero setup)
nix develop
./scripts/setup.sh
./scripts/run-demo.sh

# Option B: Manual
# Requires: Python 3.12+, Node 18+, uv, temporal CLI
./scripts/setup.sh
./scripts/run-demo.sh
```

Open **http://localhost:5173** → place an order → watch it progress.

## How It Works

```mermaid
graph LR
    subgraph Temporal["⏳ Temporal Worker"]
        WF["OrderWorkflow"] -->|publish| WS["WorkflowStream\ntopic('a2ui')"]
        WF -->|execute| ACT["Activities\nvalidate · payment · driver"]
    end

    subgraph BFF["🔌 FastAPI BFF (stateless)"]
        SSE["SSE Endpoint\n/api/sessions/{id}/stream"]
    end

    subgraph Client["⚛ React Frontend"]
        ES["EventSource"] --> MP["MessageProcessor"]
        MP --> SURF["A2uiSurface"]
    end

    WS -->|subscribe\nfrom_offset| SSE
    SSE -->|Server-Sent Events| ES
    SURF -->|user action| SIG["Signal"]
    SIG -->|cancel · modify| WF

    style Temporal fill:#1a1a2e,stroke:#7c5cfc,color:#f0f0f8
    style BFF fill:#1a1a2e,stroke:#34d399,color:#f0f0f8
    style Client fill:#1a1a2e,stroke:#e879f9,color:#f0f0f8
```

### The Key Insight

The workflow publishes **A2UI messages** — a vendor-neutral JSON format for describing UI components — to a **durable, replayable stream**. Any number of clients can subscribe to this stream and render the same UI. The BFF is completely stateless; kill and restart it without losing anything.

```python
@workflow.defn
class OrderWorkflow:
    @workflow.init
    def __init__(self, input: OrderInput):
        # Create a durable stream — survives crashes, restarts, and replay
        self.stream = WorkflowStream(prior_state=input.stream_state)
        self.ui = self.stream.topic('a2ui', type=dict)

    @workflow.run
    async def run(self, input: OrderInput) -> str:
        # Publish UI components (sent once, cached by stream)
        for msg in create_order_surface():
            self.ui.publish(msg)
        for msg in build_order_components():
            self.ui.publish(msg)

        # Business logic drives UI updates
        await workflow.execute_activity(validate_order, ...)
        self.order.stage = 'confirmed'
        for msg in update_stage('confirmed', self.order):
            self.ui.publish(msg)  # ← incremental update, not full re-render
```

## Demo Features

### 🔒 Durability (the main event)

Click **🔌 Disconnect** mid-workflow. The SSE connection closes. After 2 seconds, it reconnects and replays the full stream from offset 0. The `MessageProcessor` applies every message — the UI rebuilds identically. No state was stored in the browser.

### 💔 Fragile Mode (the contrast)

Toggle to **💔 Fragile** mode and disconnect. A dramatic overlay shows what happens without durable workflows: component tree gone, order status unknown, user actions lost. Switch back to **🔒 Durable** — everything recovers.

### 📲 Multi-Client Sync

Open the same `?wf=order-xxx` URL in a second tab (or scan the QR code). Both clients receive the same live stream. Cancel the order in one tab — watch it update in the other.

### </> Developer Mode

Toggle the protocol feed to see every A2UI message as it arrives: `createSurface`, `updateComponents`, `updateDataModel`. Click any message to inspect the raw JSON. This is the protocol powering the UI.

### ⏩ Fast Forward

The workflow uses 15-second timers between stages. Send a `fast_forward` signal to skip them instantly for demos.

## Project Structure

```
a2ui-workflow-streams/
├── backend/
│   ├── src/
│   │   ├── order_tracking/
│   │   │   ├── workflows.py       # Temporal workflow (stages, signals, stream)
│   │   │   ├── a2ui_messages.py    # Pure functions → A2UI v0.9 JSON messages
│   │   │   ├── activities.py       # Simulated activities (validate, payment, driver)
│   │   │   ├── types.py            # Dataclasses (OrderState, OrderItem, etc.)
│   │   │   └── worker.py           # Worker entry point
│   │   └── shared/
│   │       └── server.py           # FastAPI BFF (SSE, signals, demo endpoint)
│   └── pyproject.toml
├── frontend-react/
│   └── src/
│       ├── App.tsx                 # UI shell (hero, controls, fragile/durable)
│       ├── App.css                 # Dark theme, glassmorphism, A2UI overrides
│       └── hooks/
│           └── useWorkflowStream.ts  # SSE → MessageProcessor → surfaces
├── scripts/
│   ├── setup.sh                    # Install all dependencies
│   ├── run-demo.sh                 # Start all 4 services
│   └── smoke-test.sh               # Automated verification
└── flake.nix                       # Nix dev shell (Python, Node, Temporal, uv)
```

## Tech Stack

| Layer | Technology | Role |
|---|---|---|
| Orchestration | [Temporal](https://temporal.io) Python SDK ≥1.27 | Durable workflow execution |
| Streaming | `temporalio.contrib.workflow_streams` | Persistent, replayable message stream |
| UI Protocol | [A2UI](https://github.com/google/A2UI) v0.9 | Vendor-neutral component JSON |
| BFF | FastAPI + sse-starlette | Stateless SSE proxy |
| Frontend | React + `@a2ui/react` | Renders A2UI surfaces |
| Dev Shell | Nix flake | Reproducible environment |

## Key Concepts

### A2UI Messages

A2UI defines a small set of message types that incrementally build and update UI surfaces:

| Message | Purpose |
|---|---|
| `createSurface` | Register a new UI surface with a component catalog |
| `updateComponents` | Add or replace components in the surface tree |
| `updateDataModel` | Update data that components bind to via JSON paths |
| `deleteSurface` | Remove a surface |

Components reference data via `{"path": "/title"}` bindings. This separates structure (sent once) from data (updated frequently), minimizing payload size.

### Workflow Streams

A `WorkflowStream` is a durable, append-only log attached to a Temporal Workflow. Messages survive workflow restarts, server crashes, and continue-as-new. Clients subscribe with `from_offset` to replay from any point.

### Signals → Actions

When a user clicks an A2UI button, the renderer fires an action event. The React frontend sends this as a Temporal Signal to the workflow, which updates its state and publishes new UI messages. The loop is:

```
User clicks → A2UI action → HTTP POST → Temporal Signal → Workflow logic → publish() → SSE → UI update
```

## API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/api/demo` | GET | Get or create a running demo workflow |
| `/api/sessions` | POST | Create a new order workflow |
| `/api/sessions/{id}/stream` | GET | SSE stream of A2UI messages |
| `/api/sessions/{id}/signal/{name}` | POST | Send a signal (`fast_forward`, `cancel_order`, `user_action`) |
| `/api/sessions/{id}/clients` | GET | Current SSE client count |

## Running Tests

```bash
./scripts/smoke-test.sh
```

## License

Apache 2.0 — see [LICENSE](LICENSE).
