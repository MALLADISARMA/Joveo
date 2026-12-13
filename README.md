# Talent Market Scout

Talent Market Scout is a LangGraph application for evidence-backed hiring-market
research. It collects and deduplicates job postings, analyzes demand, salary, and
skills, then generates validated market briefs. A FastAPI service and React
dashboard expose the same workflow through a local web application.

> **Evidence notice:** Job postings are a proxy for advertised demand, not
> candidate supply or actual hiring outcomes. The reports in
> `talent-market-scout/samples/` use synthetic fixtures and are not real market
> evidence.

The application source is in [`talent-market-scout/`](talent-market-scout/).
This repository-level README is the GitHub landing page; see the
[complete application README](talent-market-scout/README.md) for all configuration,
CLI, testing, API, and troubleshooting details. The full
[system design and API documentation](talent-market-scout/docs/PROJECT_DOCUMENTATION.md)
covers the graph, providers, LLM boundaries, endpoints, and local setup.

## System design

```mermaid
flowchart LR
    Browser["React dashboard / Vite"] -->|"HTTP /api"| API["FastAPI"]
    API --> Service["ExecutionService"]
    Service --> Graph["LangGraph StateGraph"]
    CLI["Python CLI"] -->|"invokes directly"| Graph
    Service <-->|"execution, events, jobs, reports"| DB[("SQLite")]
    Graph -->|"guarded LangChain tool"| Adzuna["Adzuna API"]
    Graph -. "optional tool calling / narrative" .-> Gemini["Google Gemini"]
    Graph --> Files["JSON and Markdown reports"]
```

The graph uses a typed `TalentScoutState` and separates intake, search planning,
retrieval, analysis, statistics, and report generation into nodes. Conditional
edges route ambiguous requests to a human clarification pause and decide whether
to broaden a search. The API resumes a paused run with `Command(resume=...)` on
the same thread. Python calculates the numerical findings; Pydantic validates
analysis results and the final brief.

SQLite stores execution history and report snapshots. LangGraph checkpoints use
`InMemorySaver`, so an active clarification can resume while the backend process
is running, but not after a server restart. The local API has no authentication;
keep it bound to localhost or a trusted network.

## Clone and run locally (Windows)

Prerequisites: Git, Python 3.11+ (3.12 recommended), Node.js 20.19+ or 22.12+,
and npm. The frontend dependencies are pinned by `package-lock.json`.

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

Run Python commands from `Joveo\talent-market-scout`, the directory containing
`pyproject.toml`. If you cloned the repository somewhere else, substitute that
path. Never commit or share `.env`.

### Configure live search

The dashboard, API health check, and API documentation can run without provider
credentials. Live searches require Adzuna credentials and an enabled Gemini
integration; they may incur third-party API usage or charges.

Edit `.env` and set `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and `GOOGLE_API_KEY` to
your own credentials. Set `LIVE_LLM_ENABLED=true` and ensure `GOOGLE_MODEL` is
available to your Google AI account. Restart the backend after changing `.env`.
The backend keeps credentials private; they are not sent to the browser.

### Start the backend and dashboard

Use two PowerShell terminals. In Terminal 1:

```powershell
Set-Location .\Joveo\talent-market-scout
.\.venv\Scripts\Activate.ps1
python -m uvicorn talent_market_scout.api.main:app --reload --host 127.0.0.1 --port 8000
```

In Terminal 2:

```powershell
Set-Location .\Joveo\talent-market-scout\frontend
npm ci
npm run dev
```

Open **http://localhost:5173**. The Vite development server proxies API requests
to **http://127.0.0.1:8000**.

Verify the backend with:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

Interactive API documentation: **http://127.0.0.1:8000/docs**. Search submission
returns a configuration error until live provider credentials are configured.

## API quick start

Use Swagger UI at `/docs` or submit a search from PowerShell after configuring
the live providers:

```powershell
$baseUrl = "http://127.0.0.1:8000"
$body = @{
    role = "Software Engineer"
    location = "India"
    max_results = 30
} | ConvertTo-Json

$run = Invoke-RestMethod -Method Post `
    -Uri "$baseUrl/api/search" `
    -ContentType "application/json" `
    -Body $body

$run
$executionId = $run.execution_id
Invoke-RestMethod "$baseUrl/api/search/$executionId"
```

The search API returns an execution ID. Poll its status endpoint to view progress,
events, and any clarification questions. When the run is `awaiting_input`, resume
it with only the fields requested by the graph:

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

Key endpoints include `GET /api/health`, `POST /api/search`,
`GET /api/search/{execution_id}`, `POST /api/search/{execution_id}/resume`,
`GET /api/search/{execution_id}/jobs`, `GET /api/search/{execution_id}/insights`,
`GET /api/search/{execution_id}/events`, `GET /api/reports`, and
`GET /api/reports/{report_id}/pdf`. The full endpoint list and request contracts
are available in Swagger UI.

## CLI and verification

From `talent-market-scout/` with the virtual environment activated:

```powershell
python -m talent_market_scout --help
python -m talent_market_scout run --role "Software Engineer" --location "India"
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

Generate the offline assessment samples with:

```powershell
python -m examples.assessment_samples
```

This command uses synthetic fixtures and does not call external APIs. Each sample
brief is explicitly labeled synthetic; do not present its figures as live market
findings. See the [samples](talent-market-scout/samples/),
[assessment write-up](talent-market-scout/docs/ASSESSMENT_WRITEUP.md), and
[demo walkthrough](talent-market-scout/docs/ASSESSMENT_DEMO_WALKTHROUGH.md).
