# Extending the AI Concierge

The AI Concierge is a multi-agent system powered by the ADK (Agent Development Kit) running inside a Temporal Workflow. This document explains how to extend its capabilities.

## Adding a New Sub-Agent

To add a new specialized sub-agent to the concierge team, follow these steps:

1. **Create the agent instruction (prompt)**
   Define the system prompt outlining the agent's role, tools, and behavior in `backend/src/ai_concierge/agent.py`.
   ```python
   NEW_AGENT_INSTRUCTION = """You are the Delivery Specialist..."""
   ```

2. **Create tools if needed (in `tools.py`)**
   Create pure Python functions decorated with `@activity.defn`.
   ```python
   @activity.defn
   async def track_delivery() -> dict: ...
   ```

3. **Register tools as activities**
   Ensure new tools are exposed to Temporal. Use `activity_tool(tool_func, **_TOOL_TIMEOUT)` in `agent.py`.

4. **Add the agent to the orchestrator in `agent.py`**
   ```python
   delivery_specialist = LlmAgent(
       model=_model(),
       name='delivery_specialist',
       instruction=NEW_AGENT_INSTRUCTION,
       tools=[activity_tool(track_delivery, **_TOOL_TIMEOUT), a2ui_toolset],
   )
   ```
   Add it to the `sub_agents` list of the root `orchestrator` agent.

5. **Update the orchestrator's routing instructions**
   Modify the `orchestrator` agent's instruction to include routing rules for your new sub-agent.
   ```text
   - Delivery questions → transfer to `delivery_specialist`
   ```

6. **Add to the worker activity list in `worker.py`**
   Add your new `@activity.defn` functions to the Temporal worker's activity list so they can be executed.

7. **Add to `conftest.py` for testing**
   Register the new activities in your test fixtures so they can be mocked or tested properly.

## Adding a New Tool

1. **Define the function in `tools.py` with `@activity.defn`**
   ```python
   @activity.defn
   async def get_discount_code(code: str) -> dict: ...
   ```

2. **Follow the tool signature conventions**
   Tools should be pure functions (no direct side effects on the workflow state variable), and return a `dict`. The workflow intercepts the response if it needs to update server-side state (like the cart).

3. **Register with `activity_tool()` in `agent.py`**
   Pass the function to the `tools` array of the respective `LlmAgent`.
   ```python
   activity_tool(get_discount_code, **_TOOL_TIMEOUT)
   ```

4. **Add to worker and conftest**
   Register the activity function with the Temporal Worker in `worker.py` and test environments.

## Adding A2A Agent Integration

1. **Create the mock in `a2a_activities.py`**
   Define an `@activity.defn` wrapper for the inter-agent call.
   ```python
   @activity.defn
   async def a2a_check_inventory(item: str) -> dict:
       activity.logger.info(f'A2A → InventoryAgent: checking {item}')
       ...
   ```

2. **Eventually make it a real HTTP call**
   For production, replace the local function call with a real HTTP request to the remote A2A agent server, keeping it wrapped in a Temporal Activity for durability, automatic retries, and timeouts.

## Adding A2UI Components

1. **How `SendA2uiToClientToolset` works**
   The `SendA2uiToClientToolset` is an ADK toolset that gives the LLM a `send_a2ui_json_to_client` tool. It provides the LLM with the A2UI schema and catalog configuration so it understands how to construct valid UI components.

2. **What prompt instructions to give the LLM**
   Explicitly instruct the LLM when to use A2UI and what structure to build.
   ```text
   ## A2UI — Rich UI Components
   After checking inventory, ALWAYS use `send_a2ui_json_to_client` to show a status card:
   - Card → Column → [Row(Text: item name, Text: stock status)]
   ```

3. **How the workflow extracts and publishes A2UI JSON**
   The `ConciergeWorkflow` listens to function responses (`_handle_function_response`). If it finds an `a2ui_validated_json` field (injected by the toolset), it extracts the JSON messages and publishes them to the `a2ui` workflow stream topic:
   ```python
   a2ui_msgs = self._extract_a2ui(part.function_response.response)
   for a2ui_msg in a2ui_msgs:
       self.ui.publish(a2ui_msg)
   ```

## Dev Mode Tracing

The AI Concierge includes a real-time tracing panel for debugging agent behavior.

### How It Works

The workflow publishes structured trace events alongside regular A2UI messages:

```python
# In ConciergeWorkflow
self._publish_trace('agent_handoff', agent='Menu Advisor')
self._publish_trace('tool_call', tool='get_menu')
self._publish_metrics()  # tokens, cost, turns, tools
```

These are published as `updateDataModel` events on the same `a2ui` topic:
- `/trace/{id}` — Individual trace events
- `/metrics` — Cumulative session metrics

### Frontend

The `DevToolsPanel` component (`frontend-react/src/components/DevToolsPanel.tsx`) parses these events from the existing WorkflowStream messages array — no additional SSE endpoint needed.

Toggle with `D` key or the `</> Dev` button.

### Adding Custom Trace Events

To trace your own events from the workflow:

```python
self._publish_trace('my_custom_event', key1='value1', key2='value2')
```

The DevToolsPanel will display them with a default gray badge.

## Architecture Diagram (Mermaid)

```mermaid
graph TD
    subgraph Temporal ["Temporal Worker"]
        WF["ConciergeWorkflow (ADK Runner)"]
        
        subgraph Orchestrator ["Orchestrator Agent"]
            O[Root LLM]
        end
        
        subgraph SubAgents ["Sub-Agents"]
            MA[Menu Advisor]
            CM[Cart Manager]
            OC[Order Confirmer]
        end
        
        subgraph Tools ["Temporal Activities"]
            T1[Business Logic (get_menu, add_to_cart)]
            T2[A2A Calls (a2a_find_restaurants)]
        end
        
        WF --> Orchestrator
        O -- "transfer_to_agent" --> SubAgents
        SubAgents -- "tool calls" --> Tools
    end
    
    subgraph Streams ["Workflow Streams"]
        A2UI[a2ui Topic]
    end
    
    WF -- "publish A2UI JSON" --> A2UI
    A2UI -- "SSE Stream" --> Frontend["Frontend (React)"]
    Frontend -- "Temporal Signals (User Actions)" --> WF
```

## Environment Configuration

| Variable | Description |
|---|---|
| `TEMPORAL_HOST` | The address of the Temporal server (default: `localhost:7233`). |
| `CORS_ORIGINS` | Comma-separated list of allowed CORS origins for the BFF (default: `http://localhost:5173,http://localhost:5174,http://localhost:3000`). |
| `GEMINI_MODEL` | The Gemini model used by the ADK agents (default: `gemini-3.5-flash`). |
| `GOOGLE_API_KEY` | Your Google Gemini API key. Required for ADK LLM calls. |
| `WORKER_MODE` | Set to `external` to run the worker as a separate process (default: `subprocess`). |

## Docker

The project includes a production-ready `Dockerfile` and `docker-compose.yml`.

```bash
# Build and run all services
docker compose up --build

# Run just the backend
docker build -t concierge-backend backend/
docker run -e GOOGLE_API_KEY=... concierge-backend
```

The backend runs as non-root user `appuser`. In production, set `WORKER_MODE=external` so the worker runs as a separate process.
