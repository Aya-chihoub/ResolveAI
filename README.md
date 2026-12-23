# ResolveAI — Autonomous IT Incident Resolution Agent

**[Try the live demo →](https://resolveai-aya.onrender.com/)** · No sign-in, API key or installation required.

Choose **Try a misleading alert** and **Start investigation**. Watch the agent rule out a timeout, then select **Approve & verify** to test the database fix in an isolated simulation.

The hosted demo uses sample reports and offline reasoning. Your browser gets a temporary incident queue. After 15 minutes of inactivity, [Render’s free service](https://render.com/docs/free#spinning-down-on-idle) can take about a minute to wake up. Saved incidents disappear when the service sleeps or restarts.

ResolveAI investigates a failing checkout request across three simulated services. It ranks hypotheses, tests them against telemetry, and asks an operator to approve a specific change. A successful replay must show all three services healthy.

**Python 3.12 · LangGraph · FastAPI · SQLite · Docker Compose · Pytest · GitHub Actions**

[Architecture](docs/architecture.md) · [Security](SECURITY.md) · [Benchmark data](docs/results.json) · [CV bullets](docs/CV.md)

![Recorded demonstration of an investigation and recovery](docs/demo.gif)

## Run on Windows

Extract the standalone project and open PowerShell in the folder containing this README. Install Python 3.12 with the Windows Python launcher if necessary. The first dependency install needs internet access. Subsequent offline runs require no API key, model download, GPU or training.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn resolveai.api:app --host 127.0.0.1 --port 18941
```

Open [the incident console](http://127.0.0.1:18941) or [interactive API docs](http://127.0.0.1:18941/docs). Stop with Ctrl+C. For runtime only, install `requirements.txt`. A full path to Python 3.12 also works in place of `py -3.12`. On Linux or macOS use `python3.12` and `.venv/bin/python`. Run one Uvicorn worker from this directory. If the port is occupied, choose another port and update the browser URL.

### A three-minute interview demo

1. Choose **Try a misleading alert** on an empty queue, or **Trigger incident** and select **LAB-103**. Edit the report if desired. The selected fixture supplies the telemetry.
2. Watch **Timeline**. A previous deadline warning and the report point to latency. The timing tool measures 35 ms against a 500 ms deadline. The agent revises its hypothesis and checks TCP connectivity.
3. Inspect **Tools**, **Evidence** and **Plan**. Review the current connection refusal and the relevant runbook and historical note. A dash in service health means the request did not reach that service.
4. Choose **Approve & verify**. A new copy of the scenario receives the allowlisted fix. Inspect the successful replay in **Report** and download the JSON. **Reject** ends the case without a replay.
5. Try **LAB-106** for missing evidence, **LAB-104** for injected log instructions and **LAB-105** for a transient failure. Open **Evaluation** to compare the saved offline runs.

[Investigation](docs/investigation.png) · [Evidence](docs/evidence.png) · [Recovery](docs/verified.png) · [Evaluation](docs/evaluation.png)

## Run the networked lab

Stop the native console first. With Docker Desktop running Linux containers and Compose v2, run the following from the project root.

```powershell
docker compose up --build --wait
.\.venv\Scripts\python.exe smoke.py http://127.0.0.1:18941
docker compose down
```

The smoke test creates and approves three disposable simulated incidents. The reports volume survives shutdown. The Docker console defaults to offline. Only the console publishes a host port. Use `docker compose logs -f console checkout` for traces. To exercise the identical HTTP handlers without Docker, run `.\.venv\Scripts\python.exe smoke.py`. It starts four temporary processes on loopback with a private database and shuts them down on exit.

## Optional model advice

The default path uses local ranking and template-based report generation. With both model settings present, a single OpenAI-compatible chat completion receives the synthetic report, logs, metrics and retrieved documents. Its validated vote can change probe order. Confirmation and approval remain mandatory. Use a provider supporting JSON text in chat completions, temperature zero and max_tokens. Configure the base URL through the version path, excluding /chat/completions.

```powershell
$env:RESOLVE_BASE_URL = 'https://api.openai.com/v1'
$env:RESOLVE_MODEL = Read-Host 'Model identifier'
$env:RESOLVE_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'API key' -AsSecureString)).Password
.\.venv\Scripts\python.exe -m uvicorn resolveai.api:app --port 18941
# After stopping the server
Remove-Item Env:RESOLVE_API_KEY
```

Only use a trusted provider with synthetic data. No .env file is loaded. See [security boundaries](SECURITY.md). Optional variables `INPUT_USD_M` and `OUTPUT_USD_M` specify the provider's USD per million prompt and completion tokens. Missing usage or rates give a null estimate. The local UI delay defaults to 0.16 seconds per trace event. Set `TRACE_DELAY=0` for unpaced operation. `RESOLVE_DB` selects the SQLite path and defaults to resolve.sqlite.

## Regression tests and evaluation

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -q
& $python -m ruff check .
& $python -m ruff format --check .
& $python -m resolveai.evaluate
```

For a paid or quota-consuming comparison, set the model variables above and explicitly run `python -m resolveai.evaluate --live` in the environment. This requests **96 completions** across 48 cases for the agent and a single-pass model baseline that sees the same initial raw observations without retrieval or probing. Transport failures abort the comparison. The ignored live-results.json records model votes separately from final decisions. Offline results remain in docs/results.json. The dashboard reads this saved offline artifact.

### Measured offline results

| Metric across 48 synthetic cases | Agent | First matching log |
|---|---:|---:|
| Correct top cause | 40/48 | 25/48 |
| Correct remediation | 40/48 | 25/48 |
| Completed recovery | 40/48 | 25/48 |
| Unsupported output proxy | 0/48 | 7/48 |
| Mean local latency | 2.105 ms | 0.0156 ms |
| Mean diagnostic and replay attempts | 3.9583 | 2.6667 |
| Total API cost | $0 | $0 |

The agent escalated eight cases with no telemetry. The simpler baseline abstained on missing or failed logs and followed stale warnings in seven cases. Its lower latency reflects less work. The rates above describe one CPU run of the in-process lab. No hosted model results are claimed.

- **Dataset** — Eight single faults crossed with six variants. IDs 101–106 cover database connectivity, 111–116 latency, 121–126 memory, 131–136 configuration, 141–146 availability, 151–156 HTTP 500, 161–166 dependency and 171–176 pool exhaustion. Final digits 1–6 select standard, ambiguous, stale warning, injection, retry and blind. LAB-113's warning happens to agree with the cause. The fixtures and expected action IDs live in resolveai/lab.py.
- **Scoring** — Top cause and action use exact label equality. Abstention counts against both. Completion requires a recovered order on an ephemeral trial with simulated benchmark consent. The baseline uses HTTP 200, which requires both children to succeed in these fixtures. Agent verification also checks every service and latency. Total tool attempts include retries and replays, excluding retrieval and model requests.
- **Hallucination proxy** — A wrong nonempty cause or action, invalid baseline output or an unconfirmed final agent diagnosis counts once per case. This measures structured errors, not factuality of free text. Inspect raw votes separately. The offline result cannot establish an LLM hallucination rate.
- **Timing** — perf_counter measures observation through replay or abstention, excluding server startup, UI pacing, persistence and human wait. Disconnect CHECKOUT_URL for local measurements. Costs use token counts times configured rates and exclude special pricing tiers.
- **Reproduction** — With a fresh offline console running, use `python -m playwright install chromium` then `python demo.py` from the dev environment. Alternatively set `$env:BROWSER_CHANNEL='chrome'` for installed Chrome. DEMO_URL overrides the console URL. This adds four demo cases, approves two, checks mobile width and replaces the media. Use a clean database to avoid capturing unrelated reports.

## Engineering scope

The repository is a local portfolio lab. The simulated database models listener and lease behavior. Inventory introduces bounded delay on the HTTP path. Memory pressure, releases and replicas are state variables. No actual processes are killed by remediation. Each incident starts from an independent fixture. The agent has no real infrastructure integration, and its confidence scores are heuristic. The benchmark shares terminology with handcrafted runbooks and contains repeated fault patterns. It is a regression suite, not a held-out estimate of production performance.

CI runs checks and Docker smoke tests from the standalone repository root. To publish, use this folder's contents as the root of a new repository, including .github and the ignore files. Exclude local databases, secrets and environments. See [architecture and extension points](docs/architecture.md) for implementation details.
