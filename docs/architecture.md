# Architecture

## Runtime topology

```mermaid
flowchart LR
  UI[Browser] -->|same origin| API[FastAPI console]
  API -->|background job| G[LangGraph]
  G -->|trace snapshots| S[(SQLite)]
  API <-->|decision and report| S
  G --> R[Sparse retrieval]
  R --> K[Runbooks and postmortems]
  G -. optional HTTPS .-> M[Model advisor]
  G --> L[Lab adapter]
  API -->|approved trial| V[Verifier]
  V --> L
  L -->|local or HTTP| C[Checkout]
  C --> D[Database simulator]
  C --> I[Inventory]
```

The browser polls the active case while it runs. The API records a generated trace ID before scheduling work. SQLite stores JSON snapshots, including UTC timeline events, observations, ranked hypotheses, document IDs, decisions and verification. Each trace event is also logged as a JSON message. At startup a single worker marks unfinished investigations or trials interrupted. It never silently resumes an approved change.

## Decision loop

```mermaid
flowchart TD
  T[Severity and initial plan] --> O[Metrics and log analysis]
  O --> R[Retrieve documents and optional model vote]
  R --> H[Rank hypotheses]
  H -->|unconfirmed| P[Probe highest remaining candidate]
  P -->|timeout or HTTP error| F[Retry once]
  F --> U[Update evidence]
  P -->|result| U
  U -->|confirm or rule out| H
  H -->|no telemetry or budget exhausted| E[Escalate]
  H -->|confirmed| A[Select runbook and wait]
  A -->|reject| X[Rejected]
  A -->|approve once| V[Apply fix to replica and replay order]
  V -->|all healthy within budget| Y[Resolved]
  V -->|failure| Z[Discard trial]
```

### Components and contracts

| Module | Responsibility |
|---|---|
| api.py | Validate inputs, serve static assets, persist snapshots and atomically claim approval |
| agent.py | Triage, extract current signatures, implement LangGraph routing, plan remediation and verify approved replays |
| knowledge.py | Encode sixteen authored documents as normalized sparse TF-IDF vectors and retrieve up to four cosine matches per query |
| provider.py | Parse constrained advisory votes and usage-based costs |
| lab.py | Construct hidden faults and expose read-only observations, independent trials and service handlers |
| evaluate.py | Score final predictions against fixture labels, record individual results and compare baselines |

The graph shares one investigation record and a per-run Lab adapter. Only the simulator and scorer require fault labels. The ranking function sees the operator text, observation results, retrieved evidence and optional vote. The initial text determines impact classification and priority. A checkout 502 or 503 raises severity to P1. A 504 supports latency classification. Current log signatures exclude previous-window lines.

The ranker assigns four points for report terms, three for a matching log, two for high heap on the memory candidate, summed retrieval similarities and up to three from the advisor. A positive diagnostic sets the score to twelve and a contradiction or failed probe removes the candidate. Scores are divided by twelve and capped at 0.98 for display. Only a **confirmed** probe enables a plan. At most four distinct probes follow the two initial tools. No observations trigger immediate escalation. The runbook supplies the proposed step and a separate action map selects a typed fixture update.

### HTTP API

| Method | Path | Purpose |
|---|---|---|
| GET | /api/lab | Cases, mode and saved offline summary |
| POST | /api/incidents | Start with JSON `{"case":"LAB-103","report":"Checkout seems slow"}` and receive a trace ID |
| GET | /api/incidents | Latest 100 summaries |
| GET | /api/incidents/{id} | Full JSON snapshot or final report |
| POST | /api/incidents/{id}/decision | Submit `{"decision":"approve"}` or `{"decision":"reject"}` |

Both POSTs require the header `X-Resolve: operator`. A conditional SQLite UPDATE from Awaiting approval to Verifying prevents two operators from claiming a trial. A stale decision returns 409. This is concurrency control only. See [security](../SECURITY.md).

### Simulation fidelity

Each HTTP replay carries the scenario switches to checkout. Checkout processes local readiness and release checks, then calls the database and inventory sequentially. An unavailable database short-circuits inventory. Inventory sleeps for the bounded synthetic service delay. The response includes modeled durations, nested service status and log records. Probes inspect replica switches directly. A trial copies the faulty configuration, applies exactly one mapping and exercises the same request path. Switching to in-process mode skips the network and real sleep. The application stores the result, not a persistent mutation of a shared service.

To add a fault, extend Switches, FAULTS and FIXES, supply a failing request path and probe in Lab, add a BOOK entry and matching action, implement its confirmation check and expand tests. Keep benchmark labels independent from selection logic. Never add a generic execution tool.
