# Phase 5 — Web Application

Phase 5 adds a browser-based interface to Talent Market Scout without replacing
or duplicating the existing LangGraph workflow. A FastAPI adapter starts the
existing graph in a bounded worker pool and exposes validated HTTP contracts.
The React/TypeScript dashboard consumes these endpoints for search, progress,
analysis, and reports.

## What changed

- **API:** health and settings status, dashboard summary, search submission and
  status, job filtering, market insights, workflow events, clarification resume,
  and report listing/preview/download.
- **Persistence:** SQLite stores execution metadata, stage events, job snapshots,
  analysis results, and JSON/Markdown report content. Reports are isolated by
  execution ID.
- **PDF exports:** saved Markdown market briefs can be rendered on demand as
  paginated PDFs and downloaded from the Reports page; JSON export remains
  available.
- **Dashboard:** responsive navigation for overview, discovery, job explorer,
  market intelligence, execution monitor, reports, and settings. Charts and
  metrics are populated from API data; no sample or fabricated market values are
  presented as live results.
- **Human-in-the-loop:** clarification questions from LangGraph are shown in the
  monitor and submitted to the existing graph resume path.
- **Security boundaries:** credentials remain backend-only; the settings response
  reports configured/not-configured flags, not credential contents. CORS origins
  are configurable.

## Reliability and limitations

API input and filters use Pydantic validation. Each execution has its own report
location and database records; independent runs do not overwrite one another.
The UI reports API errors, polls real workflow status, and continues displaying
available partial job data when the graph records it.

SQLite persistence survives API restarts, but LangGraph checkpoint state and the
active clarification-resume handle remain in memory. A server restart therefore
cannot resume an interrupted graph. The API has no user authentication and is
intended for local or trusted-network use, not direct public exposure. Live
Adzuna/Gemini calls are not part of automated tests.

## Testing

Backend API tests use temporary SQLite databases, fixture graphs, a real LangGraph
graph with mocked provider/models, and PDF response checks. Frontend tests cover
invalid search submission, starting a search into the execution monitor, and PDF
download links. Run:

```powershell
python -m pytest -q
ruff check src tests examples
python -m compileall -q src tests examples

cd frontend
npm ci
npm test
npm run lint
npm run build
```

All automated tests avoid live API quota. To try the integrated app locally,
start the API with `python -m uvicorn talent_market_scout.api.main:app
--reload --host 127.0.0.1 --port 8000`, then run `npm run dev` from `frontend/`.
