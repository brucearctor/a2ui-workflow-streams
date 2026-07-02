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

# Nix (recommended — zero setup, includes all deps + cloudflared)
nix develop
./scripts/setup.sh
./scripts/run-demo.sh
```

Open **http://localhost:5173** → pick a scenario → watch it run.

| URL | App | Purpose |
|---|---|---|
| `localhost:5173` | Presenter | Full demo with controls, dev mode, scenario tabs |
| `localhost:5174` | Audience Kiosk | Minimal mobile-optimized viewer for phones |
| `localhost:8000` | BFF | FastAPI API + SSE proxy |
| `localhost:8233` | Temporal | Temporal Web UI |

### Expose to Phones (Live Demos)

```bash
# In a separate terminal — no signup required
./scripts/tunnel.sh
# → https://random-words.trycloudflare.com
```

Share the tunnel URL with `?wf=<workflow-id>` and audience members see the live workflow on their phones.

## Scenarios

### 🍕 Order Tracking — Single Surface

A food delivery workflow progressing through stages: Placed → Confirmed → Preparing → Shipped → Delivered.

Demonstrates:
- **Durability**: Disconnect and reconnect — UI rebuilds from stream
- **Fragile vs. Durable**: Toggle between modes to see the contrast
- **Multi-client sync**: Same workflow on multiple devices via QR code
- **Signals**: Cancel order, fast forward, user actions

### 📋 Expense Approval — Multi-Surface

An expense approval where **one workflow publishes to two A2UI topics**, rendering different UIs for different roles:

```
┌─────────────────────────┬─────────────────────────┐
│ 👤 Requester View        │ 👔 Approver View         │
│                         │                         │
│  Status: 🟡 Pending     │  [✅ Approve] [❌ Reject] │
│  (read-only, waiting)   │  (action buttons)       │
└─────────────────────────┴─────────────────────────┘
```

Demonstrates:
- **Multi-surface**: One workflow → two topics → two independent UIs
- **Role-based views**: Different A2UI surfaces for requester vs. approver
- **Cross-device interaction**: Approve on one phone, watch the other update

## How It Works

```mermaid
graph LR
    subgraph Temporal["⏳ Temporal Worker"]
        WF["Workflow"] -->|publish| T1["topic('a2ui')"]
        WF -->|publish| T2["topic('requester-ui')"]
        WF -->|publish| T3["topic('approver-ui')"]
        WF -->|execute| ACT["Activities"]
    end

    subgraph BFF["🔌 FastAPI BFF (stateless)"]
        SSE["SSE Endpoints"]
    end

    subgraph Presenter["⚛ Presenter :5173"]
        P_ES["EventSource"] --> P_MP["Processor"]
        P_MP --> P_SURF["A2uiSurface"]
    end

    subgraph Kiosk["📱 Audience :5174"]
        K_ES["EventSource"] --> K_MP["Processor"]
        K_MP --> K_SURF["A2uiSurface"]
    end

    T1 & T2 & T3 -->|subscribe| SSE
    SSE -->|SSE| P_ES
    SSE -->|SSE + cloudflared| K_ES
    P_SURF -->|signal| WF
    K_SURF -->|signal| WF

    style Temporal fill:#1a1a2e,stroke:#7c5cfc,color:#f0f0f8
    style BFF fill:#1a1a2e,stroke:#34d399,color:#f0f0f8
    style Presenter fill:#1a1a2e,stroke:#e879f9,color:#f0f0f8
    style Kiosk fill:#1a1a2e,stroke:#fbbf24,color:#f0f0f8
```

### The Key Insight

The workflow publishes **A2UI messages** — a vendor-neutral JSON format for describing UI components — to **durable, replayable streams**. Multiple topics allow different views of the same workflow. Any number of clients can subscribe and render the UI. The BFF is completely stateless.

```python
@workflow.defn
class ApprovalWorkflow:
    @workflow.init
    def __init__(self, input: ApprovalInput):
        self.stream = WorkflowStream(prior_state=input.stream_state)
        # One workflow, TWO UI surfaces
        self.requester_ui = self.stream.topic('requester-ui', type=dict)
        self.approver_ui = self.stream.topic('approver-ui', type=dict)

    @workflow.run
    async def run(self, input: ApprovalInput) -> str:
        # Publish to both surfaces
        for msg in create_requester_surface():
            self.requester_ui.publish(msg)
        for msg in create_approver_surface():
            self.approver_ui.publish(msg)

        # Wait for approval (Temporal signal from approver's button click)
        await workflow.wait_condition(lambda: self.decision is not None)

        # Update BOTH surfaces with the decision
        for msg in update_requester_status(self.state):
            self.requester_ui.publish(msg)
        for msg in update_approver_decision(self.state):
            self.approver_ui.publish(msg)
```

## Demo Features

| Feature | What It Proves |
|---|---|
| 🔒 **Durability** | Disconnect mid-workflow → reconnect → full UI rebuilds from stream |
| 💔 **Fragile Mode** | Toggle to see what happens without durable workflows (dramatic overlay) |
| 📲 **Multi-Client** | Same workflow on multiple devices via QR code or shared URL |
| 👤👔 **Multi-Surface** | One workflow publishes different UIs to different audiences |
| </> **Dev Mode** | See every A2UI message as it arrives with raw JSON inspection |
| ⏩ **Fast Forward** | Skip workflow timers instantly for demos |
| 🌐 **Tunnel** | Expose audience kiosk to phones via Cloudflare tunnel |

## Project Structure

```
a2ui-workflow-streams/
├── backend/
│   ├── src/
│   │   ├── order_tracking/
│   │   │   ├── workflows.py          # Order workflow (stages, signals, stream)
│   │   │   ├── a2ui_messages.py       # A2UI v0.9 message builders
│   │   │   ├── activities.py          # Simulated activities
│   │   │   ├── types.py               # OrderState, OrderItem, etc.
│   │   │   └── worker.py              # Worker entry point (both workflows)
│   │   ├── approval/
│   │   │   ├── workflows.py          # Approval workflow (multi-topic!)
│   │   │   ├── a2ui_messages.py       # Dual-surface message builders
│   │   │   ├── activities.py          # validate_expense, process_approval
│   │   │   └── types.py               # ApprovalState, ExpenseItem, etc.
│   │   └── shared/
│   │       └── server.py              # FastAPI BFF (SSE, signals, both scenarios)
│   └── pyproject.toml
├── frontend-react/                    # Presenter app (:5173)
│   └── src/
│       ├── App.tsx                    # Shell with scenario tabs
│       ├── App.css                    # Dark theme + glassmorphism
│       ├── components/
│       │   └── shared.tsx             # StatusBadge, EventLog, Controls, etc.
│       ├── scenarios/
│       │   ├── OrderTracking.tsx      # Order tracking scenario
│       │   └── ApprovalWorkflow.tsx   # Approval with split-view
│       └── hooks/
│           └── useWorkflowStream.ts   # SSE → MessageProcessor → surfaces
├── frontend-audience/                 # Audience kiosk (:5174)
│   └── src/
│       ├── KioskApp.tsx               # Minimal single-surface viewer
│       └── KioskApp.css               # Mobile-optimized dark theme
├── scripts/
│   ├── setup.sh                       # Install all dependencies
│   ├── run-demo.sh                    # Start all 5 services
│   ├── tunnel.sh                      # Cloudflare tunnel for phones
│   └── smoke-test.sh                  # Automated verification
└── flake.nix                          # Nix dev shell (Python, Node, Temporal,
                                       #   uv, cloudflared, git, jq, curl)
```

## API Reference

### Order Tracking

| Endpoint | Method | Description |
|---|---|---|
| `/api/demo` | GET | Get or create a running demo workflow |
| `/api/sessions` | POST | Create a new order workflow |
| `/api/sessions/{id}/stream` | GET | SSE stream of A2UI messages |
| `/api/sessions/{id}/signal/{name}` | POST | Send signal (`fast_forward`, `cancel_order`, `user_action`) |
| `/api/sessions/{id}/clients` | GET | Current SSE client count |

### Expense Approval

| Endpoint | Method | Description |
|---|---|---|
| `/api/approvals` | POST | Create a new approval workflow |
| `/api/approvals/{id}/stream/{role}` | GET | Role-based SSE stream (`requester` or `approver`) |
| `/api/approvals/{id}/signal/{name}` | POST | Send signal (`fast_forward`, `user_action`) |

## Tech Stack

| Layer | Technology | Role |
|---|---|---|
| Orchestration | [Temporal](https://temporal.io) Python SDK ≥1.27 | Durable workflow execution |
| Streaming | `temporalio.contrib.workflow_streams` | Persistent, replayable message streams |
| UI Protocol | [A2UI](https://github.com/google/A2UI) v0.9 | Vendor-neutral component JSON |
| BFF | FastAPI + sse-starlette | Stateless SSE proxy |
| Presenter | React + `@a2ui/react` | Full-featured demo app |
| Audience | React + `@a2ui/react` | Minimal mobile kiosk |
| Tunneling | Cloudflared | Expose to phones without signup |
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

### Multi-Topic Surfaces

A single workflow can create multiple topics:

```python
self.requester_ui = self.stream.topic('requester-ui', type=dict)
self.approver_ui = self.stream.topic('approver-ui', type=dict)
```

Each topic is an independent stream. Clients subscribe to the topic they need. The BFF routes based on role:

```
GET /api/approvals/{id}/stream/requester  →  topic('requester-ui')
GET /api/approvals/{id}/stream/approver   →  topic('approver-ui')
```

### Signals → Actions

When a user clicks an A2UI button, the renderer fires an action event. The frontend sends this as a Temporal Signal to the workflow, which updates its state and publishes new UI messages:

```
User clicks → A2UI action → HTTP POST → Temporal Signal → Workflow logic → publish() → SSE → UI update
```

## Running Tests

```bash
./scripts/smoke-test.sh
```

## License

Apache 2.0 — see [LICENSE](LICENSE).
