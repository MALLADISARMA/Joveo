# Talent Market Scout

Talent Market Scout is a LangGraph application for evidence-backed hiring-market
research. It collects job postings, filters duplicates and irrelevant results,
analyses demand, compensation, and skills, then produces validated JSON and
Markdown market briefs. A FastAPI backend and React dashboard expose the same
workflow through a local web application.

> **Evidence notice:** Reports are based on retrieved job postings, not candidate
> supply or actual hiring outcomes. The included sample reports use synthetic
> fixtures and are not real market evidence.

For the full system design, graph workflow, provider/LLM details, API reference,
and setup guide, see
[Project Documentation](docs/PROJECT_DOCUMENTATION.md).

## Contents

- [What it does](#what-it-does)
- [System design](#system-design)
- [Requirements](#requirements)
- [Clone and install](#clone-and-install-windows-powershell)
- [Configure live providers](#configure-live-providers)
- [Run locally](#run-the-application-locally)
- [Use the HTTP API](#use-the-http-api)
- [CLI](#cli-usage)
- [Tests](#testing)
- [Examples and sample outputs](#offline-examples-and-sample-outputs)
- [Troubleshooting](#troubleshooting)
- [Limitations](#known-limitations)

## What it does

- Accepts a role and location, asking a person to clarify broad or incomplete
  requests before searching.
- Builds a bounded search plan, calls the Adzuna jobs API through a LangChain tool,
  deduplicates results, and broadens searches when evidence is insufficient.
- Calculates counts, recency, salary percentiles, and evidence links in Python.
- Uses validated Pydantic schemas for analysis and final reports; constrained
  model-generated narrative falls back to deterministic text when unavailable.
- Provides a React dashboard for search, progress events, jobs, insights, and
  report downloads (JSON, Markdown, and PDF).
- Saves execution snapshots and reports in local SQLite and per-execution report
  directories.

## System design

```mermaid
flowchart LR
    Browser["React dashboard / Vite"] -->|"HTTP /api"| API["FastAPI"]
    API --> Service["ExecutionService"]
    Service --> Graph["LangGraph StateGraph"]
    CLI["Python CLI"] -->|"invokes directly"| Graph
    Service <-->|"execution, events, jobs, reports"| DB[("SQLite")]
    Graph -->|"validated search tool"| Adzuna["Adzuna API"]
    Graph -. "optional tool calling / narrative" .-> Gemini["Google Gemini"]
    Graph --> Files["JSON and Markdown report files"]
```

`TalentScoutState` carries intake values (`request_text`, role, location, and
clarification answers), search state (the plan, messages, postings, retry and
tool-call counts), analysis state (batch results and market statistics), and
report state (the validated brief and export paths). The message list uses
LangGraph's message reducer so model and tool messages accumulate across nodes.
The API owns request validation and execution lifecycle; the graph owns the
research workflow.

The graph workflow is:

```mermaid
flowchart TD
    Start --> Intake["Normalize role and location"]
    Intake --> Decision{"Clarification needed?"}
    Decision -->|"No"| Plan["Build search plan"]
    Decision -->|"Yes"| Pause["interrupt(): ask the user"]
    Pause -->|"Command(resume=...) on the same thread"| Plan
    Plan --> Agent["Search agent"]
    Agent --> Guard["Validate and limit tool calls"]
    Guard --> Tool["LangGraph ToolNode"]
    Tool --> Provider["Adzuna provider"]
    Provider --> Collect["Deduplicate and filter postings"]
    Collect --> Route{"Enough evidence, or retry limit reached?"}
    Route -->|"No: broaden search"| Agent
    Route -->|"Yes"| Analyze["Analyze postings in batches"]
    Analyze --> Stats["Calculate Python statistics"]
    Stats --> Brief["Build and validate Pydantic MarketBrief"]
    Brief --> Export["Export JSON and Markdown"]
```

### Key design decisions

1. **Explicit graph state and nodes:** Intake, search, analysis, and reporting are
   separate nodes. `TalentScoutState` makes data passed between them inspectable.
2. **Routing belongs to the graph:** Conditional edges decide whether to ask for
   clarification, stop searching, or broaden the search. Tool-call and retry
   budgets prevent unbounded work.
3. **Human input is resumable:** `interrupt()` pauses an ambiguous run. The API
   resumes it with `Command(resume=...)` and the same thread ID.
4. **Numbers are deterministic:** Python calculates market statistics; the model
   cannot invent counts or salary values. Pydantic validates structured outputs.
5. **Persistence has clear boundaries:** SQLite stores execution and report
   snapshots. LangGraph uses `InMemorySaver` for active checkpoints; a server
   restart loses a paused graph's checkpoint, even though its SQLite history
   remains.

## Technology stack

- Python 3.11+
- LangGraph and LangChain Core
- Pydantic
- `httpx`
- Google Gemini integration (opt-in)
- Adzuna API
- FastAPI, SQLite
- React, TypeScript, Vite, Tailwind CSS, Recharts, Lucide
- ReportLab for on-demand PDF report downloads
- pytest and Ruff

## Directory structure

```text
src/talent_market_scout/
  analysis/       Demand, salary, skill, confidence, and brief calculations
  graph/          LangGraph nodes, state, routing, and graph builder
  providers/      Adzuna and provider interfaces
  reporting/      Validated JSON and Markdown writers
  search/         Planning, deduplication, relevance, and retry logic
  schemas/        Pydantic contracts
  tools/          Validated LangChain search tool
  api/            FastAPI routes, request schemas, execution service, SQLite store
  cli.py          CLI argument and execution handling
  __main__.py     python -m entry point
frontend/         React dashboard, API client, and frontend tests
tests/            Offline backend tests for Phases 1-5
examples/         Simulated Phase 4 success/failure outputs
samples/          Assessment clear/ambiguous runs (synthetic; not live evidence)
docs/             Technical phase summaries
data/             Local SQLite database (created at runtime; ignored by Git)
reports/          Default local report destination
```

## Assessment deliverables

Generate the two deterministic, offline sample runs from the project root:

```powershell
python -m examples.assessment_samples
```

`samples/clear-request/` and `samples/ambiguous-request/` each contain a JSON
brief, a Markdown brief, and `questions.json`. The ambiguous run records the
clarification pause and answers used to resume the same thread. These outputs use
synthetic fixture postings and are clearly marked; do not present their figures as
real market findings.

The one-page architecture and limitations write-up is
[`docs/ASSESSMENT_WRITEUP.md`](docs/ASSESSMENT_WRITEUP.md). A 2–3 minute narration
and code walkthrough is in
[`docs/ASSESSMENT_DEMO_WALKTHROUGH.md`](docs/ASSESSMENT_DEMO_WALKTHROUGH.md);
record and upload the screen recording separately.

## Requirements

- Git
- Python 3.11 or newer (Python 3.12 is recommended)
- Node.js 20.19+ or 22.12+ and npm (required for the Vite frontend)
- Windows PowerShell examples below; macOS/Linux users can activate their
  virtual environment with the platform-specific command

## Clone and install (Windows PowerShell)

Clone the repository, then enter the application folder. If the code is already
on your machine, the application folder is `Joveo\talent-market-scout`, which
contains `pyproject.toml`.

```powershell
git clone https://github.com/MALLADISARMA/Joveo.git
Set-Location .\Joveo\talent-market-scout

py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}
```

If `.env` already exists, keep it and do not overwrite it with the example.
`.env` is ignored by Git.

Run Python installation and application commands from the cloned project
directory, not its parent. The project root contains `pyproject.toml`. The
editable install makes the `talent_market_scout` package importable from the CLI
and API.

Install the frontend dependencies from a second PowerShell terminal:

```powershell
Set-Location .\Joveo\talent-market-scout\frontend
npm ci
```

`npm ci` uses the committed lockfile for a reproducible installation.

## Configure live providers

The app and API documentation can start without provider credentials. Live
searches require credentials and may incur third-party API usage or charges.
Never commit, publish, or share `.env`.

Open `.env` in a text editor and set:

| Variable | Required for | Notes |
|---|---|---|
| `ADZUNA_APP_ID` | Live job retrieval | Obtain from Adzuna; keep private. |
| `ADZUNA_APP_KEY` | Live job retrieval | Obtain from Adzuna; keep private. |
| `GOOGLE_API_KEY` | Gemini tool-calling and narrative | Keep private; use a model available to your account. |
| `LIVE_LLM_ENABLED` | Live model use | Set to `true` only when using live Gemini. |
| `GOOGLE_MODEL` | Model selection | Defaults to the value in `.env.example`; confirm it is available to your key. |
| `ADZUNA_DEFAULT_COUNTRY` | Country inference fallback | Defaults to `in` (India). |
| `FRONTEND_ORIGINS` | Browser/API cross-origin requests | Defaults to `http://localhost:5173`. |

Both Adzuna credentials and an enabled/configured Gemini model are required for
live API searches. Without them, the API health check and Swagger documentation
remain available, while search submission returns a configuration error. Other
analysis thresholds, retry limits, currency defaults, and storage paths are
documented in `.env.example`. Restart the backend after changing `.env`.

## Run the application locally

Run the backend and frontend in **separate terminals**.

### Terminal 1 — FastAPI backend

Start the terminal in `Joveo\talent-market-scout`, the directory containing
`pyproject.toml`:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn talent_market_scout.api.main:app --reload --host 127.0.0.1 --port 8000
```

Keep this terminal open. The API binds to localhost for local development.

### Terminal 2 — React dashboard

```powershell
Set-Location .\Joveo\talent-market-scout\frontend
npm run dev
```

Open **http://localhost:5173**. The Vite development server proxies `/api`
requests to the backend at `http://127.0.0.1:8000`.

### Verify the backend

In a third PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

An available backend returns `status: ok` and `database: ok`. Interactive
endpoint documentation is available at **http://127.0.0.1:8000/docs**; the
OpenAPI schema is at **http://127.0.0.1:8000/openapi.json**.

### Dashboard pages

- **Overview:** recent executions and reports
- **Run discovery:** submit a role, location, and result target
- **Job explorer:** filter collected postings
- **Market intelligence:** view demand, salary, and skills evidence
- **Execution monitor:** inspect progress, events, and clarification prompts
- **Reports:** preview and download JSON, Markdown, or PDF briefs
- **Settings:** inspect provider configuration status without revealing key values

## Use the HTTP API

The API is served by FastAPI. Use Swagger UI at `/docs` to explore and call
endpoints interactively. The following PowerShell example starts a live search;
configure the Adzuna and Google credentials first:

```powershell
$baseUrl = "http://127.0.0.1:8000"
$requestBody = @{
    role = "Software Engineer"
    location = "India"
    max_results = 30
} | ConvertTo-Json

$accepted = Invoke-RestMethod `
    -Method Post `
    -Uri "$baseUrl/api/search" `
    -ContentType "application/json" `
    -Body $requestBody

$accepted
$executionId = $accepted.execution_id
Invoke-RestMethod "$baseUrl/api/search/$executionId"
```

Search submission returns HTTP `202` with an `execution_id` and `status_url`.
Poll `GET /api/search/{execution_id}` to follow its status and events. If it
returns `awaiting_input`, send the answers from the clarification prompt to the
resume endpoint:

```powershell
$resumeBody = @{
    answers = @{
        specialization = "Software"
        target_area = "Austin"
    }
} | ConvertTo-Json -Depth 4

Invoke-RestMethod `
    -Method Post `
    -Uri "$baseUrl/api/search/$executionId/resume" `
    -ContentType "application/json" `
    -Body $resumeBody
```

Only send fields actually requested by the execution. Resume is available while
the API process and its in-memory graph checkpoint are still running.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Check API and SQLite availability |
| `GET` | `/api/settings` | Read configured/not-configured provider status |
| `POST` | `/api/search` | Queue a validated market search |
| `GET` | `/api/search/{execution_id}` | Read status, clarification, warnings, and events |
| `POST` | `/api/search/{execution_id}/resume` | Resume a run waiting for human input |
| `GET` | `/api/search/{execution_id}/jobs` | Read collected postings |
| `GET` | `/api/search/{execution_id}/insights` | Read analysis insights |
| `GET` | `/api/search/{execution_id}/events` | Read workflow events |
| `GET` | `/api/search/{execution_id}/reports` | List reports for an execution |
| `GET` | `/api/reports` | List saved reports |
| `GET` | `/api/reports/{report_id}` | Preview a saved report |
| `GET` | `/api/reports/{report_id}/download` | Download the saved report |
| `GET` | `/api/reports/{report_id}/pdf` | Download a PDF market brief |
| `GET` | `/api/dashboard/summary` | Read dashboard summary metrics |

## Dashboard configuration

The dashboard uses the Vite proxy in `frontend/vite.config.ts` during local
development. To point it at a different API, set `VITE_API_BASE_URL` before
starting Vite. If the browser origin differs from the default, add that exact
origin to `FRONTEND_ORIGINS` in the backend `.env`. Provider credentials remain
on the backend and are never sent to the browser.

## CLI usage

Show help:

```powershell
python -m talent_market_scout --help
python -m talent_market_scout run --help
```

Run a live workflow:

```powershell
python -m talent_market_scout run --role "Software Engineer" --location "India"
python -m talent_market_scout run --role "AI Engineer" --location "Bangalore" --max-results 50 --format json
python -m talent_market_scout run --role "Data Analyst" --location "Austin, Texas" --max-results 25 --format markdown --output reports\data-analyst
python -m talent_market_scout run --role "Software Engineer" --location "India" --format both --thread-id engineering-india-1
```

`--format` accepts `json`, `markdown`, or `both`. `--max-results` accepts 1-500.
The CLI uses exit code `0` for success, `2` for argument/configuration problems,
`1` for workflow/report failure, and `3` for a clarification interruption.

## Testing

Run the complete offline suite:

```powershell
python -m pytest -q
ruff check src tests examples
python -m compileall -q src tests examples
```

The test suite explicitly disables live LLM access, even if your local `.env`
enables it, and uses mocked providers/models.

Run frontend checks after installing frontend dependencies:

```powershell
Set-Location .\Joveo\talent-market-scout\frontend
npm ci
npm test
npm run lint
npm run build
```

Focused phases:

```powershell
python -m pytest -q tests/test_intake.py
python -m pytest -q tests/test_phase2.py
python -m pytest -q tests/test_phase3.py
python -m pytest -q tests/test_phase4.py
```

## Offline examples and sample outputs

```powershell
python -m examples.assessment_samples
python -m examples.phase4_samples
```

These sample generators use synthetic fixtures and make no external API calls.
Every sample report is marked as synthetic and must not be presented as real
market evidence. The assessment generator creates:

- `samples/clear-request/`: “Data Analyst, Bangalore”; no clarification questions
- `samples/ambiguous-request/`: “Engineer, Texas”; questions and same-thread resume

The Phase 4 generator also creates:

- [Sample success JSON](examples/sample-success/market_brief.json)
- [Sample success Markdown](examples/sample-success/market_brief.md)
- [Failure/recovery JSON](examples/sample-failure-recovery/market_brief.json)
- [Failure/recovery Markdown](examples/sample-failure-recovery/market_brief.md)

The interactive graph demos are also available:

```powershell
python -m talent_market_scout.demo
python -m talent_market_scout.demo_phase3
```

These graph demos use the project configuration. Set `LIVE_LLM_ENABLED=false`
before running them if you want to ensure they do not call the live model.

## Troubleshooting

- **`pip install -e ".[dev]"` says no `pyproject.toml`:** change to the cloned
  project root (the directory containing `pyproject.toml`) before installing.
  Do not run that command from the parent folder.
- **PowerShell blocks virtual-environment activation:** run
  `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` in that
  terminal, then activate `.venv` again.
- **The dashboard says the API is unavailable:** keep the backend terminal open
  and check `Invoke-RestMethod http://127.0.0.1:8000/api/health`. Confirm Vite is
  using port `5173` and the API is using port `8000`.
- **Search returns a configuration error:** confirm both Adzuna values,
  `GOOGLE_API_KEY`, and `LIVE_LLM_ENABLED=true` are set in `.env`, then restart
  the backend. Do not paste API keys into issues or logs.
- **A completed run has zero postings or a provider warning:** inspect its
  execution events and report warnings. Zero retrieved postings are not evidence
  that the market has no demand.
- **Clarification cannot resume after restarting the API:** this version keeps
  graph checkpoints in memory. Start a new execution; SQLite history does not
  restore the active graph checkpoint.
- **Frontend reports an unsupported Node version:** install Node.js 20.19+ or
  22.12+, then run `npm ci` again in `frontend/`.

## Reliability behavior

- Search and HTTP retries have separate, explicit limits.
- Search broadening stops after at most two levels.
- Tool calls are capped per attempt and per run.
- Duplicate provider records and repeated queries are removed.
- Malformed provider records are skipped individually.
- Missing salaries remain visible but do not create compensation observations.
- Partial skill/batch failures remain in report notes and failed-posting lists.
- Invalid environment values produce a configuration error rather than an unbounded
  traceback.
- LangGraph in-memory checkpoints support interruption and resume for the active
  process; cross-process persistence is not included.

## Known limitations

- Adzuna and live Gemini credentials and network access are required for live CLI runs.
- Live Adzuna and Gemini calls are not exercised by the automated suite.
- Currency conversion is not live: cross-currency analysis requires an injected,
  dated, attributable rate provider.
- Unknown salary periods and ambiguous symbol-only currencies are excluded.
- Posting data is a proxy for observed hiring demand, not actual candidate supply
  or hiring volume.
- The existing checkpoint is process-memory-only.
- API clarification resume is process-local; a server restart does not recover
  the graph's in-memory checkpoint, although execution and partial result snapshots
  remain in SQLite.
- The API does not include user authentication or authorization. Bind it to
  localhost or a trusted network; do not expose it directly to the public internet.
- Production hosting, container deployment, and paid infrastructure are not
  included.
