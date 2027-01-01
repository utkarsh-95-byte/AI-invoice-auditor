# Phase 1 — Startup and the service map

Start here. Spend about 40 minutes tracing the entry points. By the end, you should be able to point to the code that starts the UI, serves the API, and starts the invoice watcher.

## Follow this reading order

| Step | File and reading target | What this file contributes |
| --- | --- | --- |
| 1 | [docker-compose.yml](../../docker-compose.yml) · `agent-orchestrator`, `streamlit-ui`, and `document-mcp` | Gives each process its command, network addresses, dependencies, configuration, and mounts. Find the `./storage:/app/storage` mount and trace how the document service sees a path received from the orchestrator. |
| 2 | [docker/app.Dockerfile](../../docker/app.Dockerfile) · build stages and copied files | Shows how the shared application image packages the Python code and document-processing dependencies. Compare its defaults with the per-service commands in Compose. |
| 3 | [shared/config/settings.py](../../shared/config/settings.py) · `Settings`, `get_settings`, `validate_startup` | Maps environment variables to typed settings such as directories, model aliases, and service URLs. Follow `incoming_dir` or `document_mcp_url` from Compose to the settings object. |
| 4 | [orchestrator/main.py](../../orchestrator/main.py) · `app`, `include_router`, `lifespan`, `security_and_tracing_middleware` | Builds the FastAPI app, registers its routes, starts and stops background work, and handles request IDs, optional API-key checks, and rate limiting. |
| 5 | [streamlit_ui/app.py](../../streamlit_ui/app.py) then [streamlit_ui/api_client.py](../../streamlit_ui/api_client.py) · `__init__`, `get_health`, `list_invoices` | The Streamlit landing page uses an HTTP client configured with `AGENT_BASE_URL`. The client is the handoff from UI code to FastAPI. |
| 6 | [orchestrator/api/health.py](../../orchestrator/api/health.py) · `health` and `readiness` | Gives you a small request to trace. `/health` returns service and connection indicators. `/ready` returns 503 when PostgreSQL or Qdrant fails its check. Redis is reported in the readiness body. |
| 7 | [streamlit_ui/pages/1_Dashboard.py](../../streamlit_ui/pages/1_Dashboard.py) then [orchestrator/api/invoices.py](../../orchestrator/api/invoices.py) · `list_invoices` | The dashboard fetches records through the client, filters them, and displays the results. The API handler delegates the list read to the invoice repository. |

## Trace startup and one request

Compose starts services according to their dependency conditions. The orchestrator command is `uvicorn orchestrator.main:app`. Uvicorn imports the module, where the app and routers are assembled. The FastAPI lifespan then validates startup settings, registers the watcher with the processor, attempts interrupted-job recovery, starts the watcher, and schedules index recovery. Shutdown stops the watcher and processor and closes persistence resources.

The UI process runs `streamlit run streamlit_ui/app.py`. From inside Compose, it contacts `http://agent-orchestrator:8000` using the service name. Trace the health card through `get_health()` to `GET /health`. Trace the dashboard through `list_invoices()` to `GET /invoices`.

```mermaid
flowchart LR
    Browser --> UI["Streamlit"]
    UI --> API["FastAPI orchestrator"]
    Folder["Incoming folder"] --> Watcher["Invoice watcher"]
    Watcher --> Worker["Invoice processor"]
    API --> Worker
    Worker --> Graph["Invoice LangGraph"]
    Graph --> Services["Agent handlers and tools"]
    API --> PG["PostgreSQL"]
    Services --> ERP["Mock ERP"]
    Graph --> Vector["Qdrant via indexing"]
```

Keep four storage roles in mind as you read further. The shared filesystem holds documents and report files. PostgreSQL holds invoice audit records and can hold graph checkpoints. Redis provides caches and locks. Qdrant stores vectors for document search. LiteLLM is the gateway for model calls.

## Practice and interview check

1. From source alone, draw the calls made when the dashboard opens. Mark the HTTP boundary and name the file on each side.
2. Locate the watcher startup and the graph compilation. Which one runs during lifespan and which happens when the graph module is imported? Use [main_graph.py](../../orchestrator/graph/main_graph.py) to check the second answer.
3. Explain what a successful `/health` response tells you. A strong answer distinguishes the liveness response, the body’s dependency indicators, the `/ready` checks, and the evidence an end-to-end audit would provide.
4. Give a 45-second overview. “Streamlit calls the FastAPI orchestrator. The orchestrator accepts invoices from uploads and a directory watcher, runs a LangGraph audit, saves the results, and provides API routes for review, reports, and invoice questions.”

Do this phase as a source walkthrough. The later exercises use synthetic examples and mocked tests so you can study without consuming provider quota.

Next · [Phase 2 — Uploads, deduplication, and background jobs](02-ingestion-and-background-jobs.md)
