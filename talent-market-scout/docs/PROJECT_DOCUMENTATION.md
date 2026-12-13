# Talent Market Scout — Project Documentation

Talent Market Scout is a local-first application for researching advertised
hiring demand from job postings. It uses a LangGraph workflow, an Adzuna jobs
provider, optional Google Gemini tool-calling and structured narrative, Python
statistics, Pydantic contracts, a FastAPI service, and a React dashboard.

> **Evidence and sample-data notice:** Job postings are a proxy for advertised
> demand. They do not measure candidate supply or actual hiring outcomes.
> Reports under `samples/` and `examples/` contain synthetic fixtures for
> demonstrating the workflow; do not use their figures as real market evidence.

## Contents

- [Product scope](#product-scope)
- [Architecture](#architecture)
- [Graph workflow](#graph-workflow)
- [State and checkpointing](#state-and-checkpointing)
- [Providers, APIs, and LLM use](#providers-apis-and-llm-use)
- [Analysis and report contracts](#analysis-and-report-contracts)
- [HTTP API](#http-api)
- [Local installation and run](#local-installation-and-run)
- [CLI and sample runs](#cli-and-sample-runs)
- [Configuration](#configuration)
- [Persistence and security](#persistence-and-security)
- [Testing](#testing)
- [Limitations and failure handling](#limitations-and-failure-handling)
- [Repository map](#repository-map)

## Product scope

The application accepts a role and location, retrieves matching job ads, removes
duplicates, analyzes available evidence, and creates a market brief. The brief
can include posting counts and recency, employer counts, normalized salary
statistics, evidence-backed skills, confidence notes, limitations, and
recommendations when the available evidence supports them.

It is not a candidate database, a candidate-supply estimator, or a guarantee of
market coverage. No unsupported salary or skill finding should be inferred from
an empty or sparse search.

## Architecture

```mermaid
flowchart LR
    Browser["React / Vite dashboard"] -->|"HTTP /api"| API["FastAPI"]
    API --> Service["ExecutionService"]
    Service --> Graph["LangGraph StateGraph"]
    CLI["Python CLI"] -->|"direct graph invocation"| Graph
    Service <-->|"execution snapshots, events, jobs, reports"| DB[("SQLite")]
    Graph -->|"validated search tool"| Adzuna["Adzuna Jobs API"]
    Graph -. "optional tool calls and narrative" .-> Gemini["Google Gemini"]
    Graph --> Files["JSON and Markdown report files"]
    API --> PDF["On-demand PDF renderer"]
```

### Component responsibilities

| Component | Responsibility |
|---|---|
| React dashboard | Search form, execution monitor, job explorer, market insights, and report UI |
| FastAPI | Validates HTTP input, queues executions, exposes status/events/results, and resumes clarification |
| `ExecutionService` | Runs graph instances in a bounded thread pool and maps graph progress into stored events |
| LangGraph | Owns intake, search, analysis, routing, and report-generation workflow |
| Adzuna client | Calls the jobs endpoint and normalizes provider responses to `JobPosting` records |
| Gemini integration | Optionally selects search tool calls and produces constrained skill/narrative outputs |
| Python analysis | Calculates counts, recency, salaries, percentiles, confidence, and evidence references |
| Pydantic schemas | Validate API requests, postings, intermediate analysis, and the final `MarketBrief` |
| SQLite and report files | Persist execution snapshots, events, job/report content, and per-run exported reports |

### Why the system is structured this way

- **Explicit graph state:** Nodes exchange a typed `TalentScoutState`; the workflow
  is inspectable and testable without combining every decision in one prompt.
- **Graph-level routing:** Conditional edges decide whether to clarify, broaden a
  search, finish retrieval, or move into analysis.
- **Bounded external work:** Query validation, deduplication, transport retries,
  search broadening limits, and tool-call budgets restrict repeated work.
- **Deterministic numbers:** Python calculates numerical results; the model is
  instructed not to invent counts, salaries, employers, skills, or URLs.
- **Validated boundaries:** Pydantic rejects malformed inputs and invalid
  structured analysis before it becomes a report.
- **Separate persistence responsibilities:** SQLite records user-visible
  execution history, while LangGraph checkpoint state remains in memory.

## Graph workflow

```mermaid
flowchart TD
    Start --> Intake["Normalize role and location"]
    Intake --> Clarify{"Clarification required?"}
    Clarify -->|"No"| Plan["Build deterministic search plan"]
    Clarify -->|"Yes"| Pause["interrupt(): ask the user"]
    Pause -->|"Resume with answers on same thread"| Plan
    Plan --> Agent["Search agent"]
    Agent --> Guard["Validate / deduplicate / cap tool calls"]
    Guard --> ToolNode["LangGraph ToolNode"]
    ToolNode --> JobsTool["@tool search_jobs"]
    JobsTool --> Adzuna["Adzuna provider"]
    Adzuna --> Collect["Normalize, deduplicate, filter relevance"]
    Collect --> Enough{"Target reached or retry budget exhausted?"}
    Enough -->|"Not yet"| Broaden["Broaden search plan"]
    Broaden --> Agent
    Enough -->|"Yes"| Batch["Prepare and analyze batches"]
    Batch --> Stats["Calculate Python market statistics"]
    Stats --> Brief["Build and validate MarketBrief"]
    Brief --> Export["Write JSON and Markdown"]
```

The intake clarification route is deterministic: the graph detects missing or
overly broad values before retrieval. The search route finishes when the target
is met or the configured retry/tool-call budget is exhausted; otherwise it
broadens within the configured limits. Analysis runs in sequential batches and
retains usable results when individual items fail.

## State and checkpointing

`TalentScoutState` is a `TypedDict` in
[`src/talent_market_scout/graph/state.py`](../src/talent_market_scout/graph/state.py).
Its fields are grouped by workflow responsibility:

- **Intake:** `request_text`, `role`, `location`, `seniority`, `work_mode`,
  `currency`, `clarifications`, `clarification_answers`,
  `needs_clarification`, and `intake_complete`.
- **Search:** `search_plan`, `messages`, `postings`, `executed_queries`,
  `search_attempts`, `retry_count`, tool/API-call counts, result counts, and
  search status/errors.
- **Analysis:** relevant/filtered postings, batches, batch index, failed
  analyses, demand/compensation/skills outputs, market statistics, and
  confidence notes.
- **Reporting and run metadata:** final brief, JSON/Markdown report content and
  paths, report formats, `thread_id`, and run notes.

For an ambiguous request, the clarification node calls LangGraph `interrupt()`.
The API displays the questions and accepts an `answers` object, then resumes the
same execution using `Command(resume=answers)` and the execution ID as its
`thread_id`.

The graph uses `InMemorySaver`. The API retains the active graph instance and
checkpoint while the process is running. SQLite history survives a restart, but
the in-memory graph checkpoint and active resume handle do not; an interrupted
run cannot be resumed after restarting the backend.

## Providers, APIs, and LLM use

### Adzuna Jobs API

The provider in `src/talent_market_scout/providers/adzuna.py` makes HTTP requests
to:

```text
https://api.adzuna.com/v1/api/jobs/{country_code}/search/{page}
```

The request includes the app credentials, requested title and location, page
size, maximum posting age, and optional distance. Provider results are
normalized into the project’s `JobPosting` schema. The client handles bounded
transport retries and reports sanitized timeout, authentication, rate-limit,
HTTP, and malformed-response errors.

The search function is defined as a LangChain `@tool` named `search_jobs` in
`src/talent_market_scout/tools/jobs_search_tool.py`. When a live model is
configured, the search agent binds that tool to the model. A guard checks tool
names, arguments, search-plan scope, duplicates, and budgets before LangGraph’s
`ToolNode` executes it.

### Google Gemini

The optional model is constructed with `ChatGoogleGenerativeAI` from
`langchain-google-genai`. Live model use requires `GOOGLE_API_KEY` and
`LIVE_LLM_ENABLED=true`.

The model has a constrained role:

1. **Search:** choose valid `search_jobs` tool calls from the graph’s search
   plan. Python performs the provider call and validates the tool arguments.
2. **Skills:** optionally return structured skill evidence for a posting batch.
3. **Narrative:** optionally return a constrained summary and hiring-outlook
   reason. It is not the source of numeric findings.

Structured responses use Pydantic models, including `SkillExtractionResult`,
`BriefNarrative`, and `MarketBrief`. If structured narrative generation fails
after bounded retries, the application records a warning and uses a deterministic
summary.

### Currency conversion

The statistics layer accepts an injected, dated rate provider. No live FX service
is configured by default. Compensation that lacks a known period or verified
conversion is excluded rather than guessed.

## Analysis and report contracts

The final brief schema is `MarketBrief` in
[`src/talent_market_scout/schemas/brief.py`](../src/talent_market_scout/schemas/brief.py).
Its nested models represent evidence-backed insights, salary recommendations,
hiring outlook, run notes, and market statistics.

The report pipeline:

1. Validates source postings and analysis batches.
2. Calculates demand, recency, employer counts, salary statistics, skill
   frequencies, and confidence in Python.
3. Attaches posting IDs to evidence-backed findings.
4. Validates the assembled `MarketBrief`.
5. Writes JSON and Markdown reports; the API can render the Markdown report as a
   PDF on demand.

Every statistic should be traceable to the retrieved postings included in that
run. Missing evidence is represented as unavailable or accompanied by a
limitation/warning.

## HTTP API

The FastAPI application is `talent_market_scout.api.main:app`. Interactive
Swagger UI is available at `http://127.0.0.1:8000/docs`; OpenAPI JSON is at
`http://127.0.0.1:8000/openapi.json`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Check API and SQLite health |
| `GET` | `/api/settings` | Return provider configuration status without credential values |
| `GET` | `/api/dashboard/summary` | Return dashboard summary metrics |
| `POST` | `/api/search` | Validate and queue a search; returns HTTP 202 |
| `GET` | `/api/search/{execution_id}` | Get status, warnings, clarification questions, and events |
| `POST` | `/api/search/{execution_id}/resume` | Resume a run waiting for human answers |
| `GET` | `/api/search/{execution_id}/events` | Read workflow events |
| `GET` | `/api/search/{execution_id}/jobs` | Read and filter collected jobs |
| `GET` | `/api/search/{execution_id}/insights` | Read statistics and final brief |
| `GET` | `/api/search/{execution_id}/reports` | List reports for one execution |
| `GET` | `/api/reports` | List saved reports |
| `GET` | `/api/reports/{report_id}` | Preview a saved report |
| `GET` | `/api/reports/{report_id}/download` | Download JSON or Markdown |
| `GET` | `/api/reports/{report_id}/pdf` | Render/download a PDF brief |

### Start a search with PowerShell

Live search submission requires Adzuna credentials and enabled Gemini access:

```powershell
$baseUrl = "http://127.0.0.1:8000"
$body = @{
    role = "Engineer"
    location = "Texas"
    max_results = 10
} | ConvertTo-Json

$run = Invoke-RestMethod -Method Post `
    -Uri "$baseUrl/api/search" `
    -ContentType "application/json" `
    -Body $body

$run
$executionId = $run.execution_id
Invoke-RestMethod "$baseUrl/api/search/$executionId"
```

Poll `GET /api/search/{execution_id}` until the run completes or reports
`awaiting_input`. For this example, if the graph asks for `specialization` and
`target_area`, resume with:

```powershell
$answers = @{
    answers = @{
        specialization = "Software"
        target_area = "Austin"
    }
} | ConvertTo-Json -Depth 4

Invoke-RestMethod -Method Post `
    -Uri "$baseUrl/api/search/$executionId/resume" `
    -ContentType "application/json" `
    -Body $answers
```

Only provide fields actually requested in that run. Resume must happen while the
same backend process still holds the graph checkpoint.

## Local installation and run

### Prerequisites

- Git
- Python 3.11+ (3.12 recommended)
- Node.js 20.19+ or 22.12+ and npm
- Windows PowerShell for the commands below

### Clone and install

From the directory where you want the repository:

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

Run Python commands from `Joveo\talent-market-scout`, which contains
`pyproject.toml`. If you cloned elsewhere, substitute your clone path. Keep
`.env` private; the repository ignores it.

Install frontend dependencies from a second terminal:

```powershell
Set-Location .\Joveo\talent-market-scout\frontend
npm ci
```

### Start services

**Terminal 1 — backend**, from the application directory:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn talent_market_scout.api.main:app --reload --host 127.0.0.1 --port 8000
```

**Terminal 2 — frontend**, from the clone’s parent directory:

```powershell
Set-Location .\Joveo\talent-market-scout\frontend
npm run dev
```

Open `http://localhost:5173`. Check the backend with:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

The API health check and dashboard can start without provider keys. A live search
returns a configuration error until credentials are configured. Restart the
backend after changing `.env`.

## CLI and sample runs

Run commands from the application directory with `.venv` active:

```powershell
python -m talent_market_scout --help
python -m talent_market_scout run --role "Software Engineer" --location "India"
```

The CLI accepts `--format json|markdown|both`, `--max-results`, `--output`, and
`--thread-id`; see `python -m talent_market_scout run --help`.

Generate the two assessment runs:

```powershell
python -m examples.assessment_samples
```

This generator uses deterministic synthetic providers and makes no live API
calls. `samples/clear-request/` demonstrates a request that does not need
clarification; `samples/ambiguous-request/` records the interruption, questions,
answers, and same-thread resume. Both briefs are visibly labeled synthetic.

## Configuration

Copy `.env.example` to `.env` and set values as needed. Important settings:

| Variable | Purpose |
|---|---|
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Credentials for live job retrieval |
| `GOOGLE_API_KEY` | Credential for live Gemini use |
| `LIVE_LLM_ENABLED` | Must be `true` to enable live model calls |
| `GOOGLE_MODEL` | Gemini model ID available to your account |
| `ADZUNA_DEFAULT_COUNTRY` | Fallback country code; default is `in` |
| `ADZUNA_TIMEOUT_SECONDS` | Provider request timeout |
| `ADZUNA_MAX_TRANSPORT_RETRIES` | Bounded HTTP transport retries |
| `ADZUNA_RESULTS_PER_PAGE`, `ADZUNA_MAX_PAGES_PER_QUERY` | Retrieval page limits |
| `TARGET_POSTINGS`, `MIN_RELEVANT_POSTINGS` | Search target and minimum evidence |
| `MAX_SEARCH_BROADENING_RETRIES` | Search broadening limit |
| `SEARCH_MAX_TOOL_CALLS_PER_ATTEMPT`, `SEARCH_MAX_TOOL_CALLS_TOTAL` | Tool-call budgets |
| `TALENT_MARKET_SCOUT_DB` | SQLite database path |
| `REPORTS_DIRECTORY` | Generated report directory |
| `FRONTEND_ORIGINS` | Allowed browser origins for API requests |

Other batch, currency, confidence, and recommendation defaults are listed in
`.env.example`. The settings endpoint returns whether credentials are configured,
not the credential values.

## Persistence and security

- SQLite stores execution records, stage events, job snapshots, analysis
  snapshots, and report contents.
- Reports are also written into execution-specific directories under
  `REPORTS_DIRECTORY`.
- Graph checkpoints and active clarification handles are process-local. They
  are not restored from SQLite after a backend restart.
- The API does not provide user authentication/authorization. Bind it to
  localhost or a trusted network; do not expose it directly to the public
  internet.
- Do not commit `.env`, keys, generated local databases, or private reports.
- Live Adzuna and Gemini requests may incur usage or charges. Automated tests and
  the assessment sample generator do not make those calls.

## Testing

From `talent-market-scout/` with `.venv` active:

```powershell
python -m pytest -q
ruff check src tests examples
python -m compileall -q src tests examples
```

Frontend checks:

```powershell
Set-Location frontend
npm ci
npm test
npm run lint
npm run build
```

Tests use fixtures and mocked providers/models; they do not depend on paid API
quota.

## Limitations and failure handling

- Search quality depends on provider coverage, query wording, location
  normalization, and provider availability. A zero-result run does not mean
  there are no jobs in the market.
- Adzuna authentication failures, rate limits, timeouts, malformed responses,
  and server errors are surfaced as sanitized warnings/errors; retries are
  bounded and valid postings may be retained.
- Gemini can reject a model ID, rate-limit requests, or return invalid structured
  output. Narrative falls back to deterministic text; failed analyses and
  warnings are recorded.
- Salary analysis excludes unknown periods and unverified currency conversion.
  Cross-currency conversion requires an injected, attributable rate provider.
- Confidence is based on the number and quality of retrieved postings; it is not
  a guarantee of representativeness.
- Current reports describe observed advertised demand only, not candidate
  availability or realized hiring.

## Repository map

```text
talent-market-scout/
  src/talent_market_scout/
    api/          FastAPI routes, execution service, SQLite store, request schemas
    graph/        StateGraph nodes, state, routing, interrupt/resume
    providers/    Adzuna client and provider interfaces
    tools/        Validated LangChain jobs-search tool
    analysis/     Batching, skills, salary, statistics, brief generation
    schemas/      Pydantic analysis and brief contracts
    reporting/    JSON and Markdown exports
  frontend/       React, TypeScript, Vite dashboard and tests
  tests/          Offline backend tests
  examples/       Synthetic workflow and recovery examples
  samples/        Assessment clear and ambiguous sample runs
  docs/           Architecture summaries, assessment write-up, demo script
  data/           Local SQLite data (runtime-created)
  reports/        Generated per-execution report files
```

Related material: [setup and user guide](../README.md),
[assessment write-up](ASSESSMENT_WRITEUP.md), and
[demo walkthrough](ASSESSMENT_DEMO_WALKTHROUGH.md).
