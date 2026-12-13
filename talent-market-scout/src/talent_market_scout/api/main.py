"""FastAPI adapter for the existing Talent Market Scout graph."""

import os
import re
import uuid
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from ..config import ConfigurationError, get_settings
from .pdf import render_markdown_pdf
from .schemas import (
    ActivitySummary,
    APIError,
    DashboardSummary,
    EventsResponse,
    ExecutionAccepted,
    ExecutionEvent,
    ExecutionStatus,
    HealthResponse,
    InsightsResponse,
    JobPage,
    JobRecord,
    ReportContent,
    ReportSummary,
    ResumeRequest,
    SearchFilters,
    SearchRequest,
    SettingsResponse,
)
from .service import ExecutionService
from .store import SQLiteStore


def _validated_uuid(value: str, resource: str) -> str:
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError) as exc:
        raise HTTPException(
            status_code=404,
            detail=f"{resource} was not found.",
        ) from exc


def _package_version() -> str:
    try:
        return version("talent-market-scout")
    except PackageNotFoundError:
        return "0.1.0"


def _report_summary(value: dict[str, Any]) -> ReportSummary:
    return ReportSummary(
        report_id=value["report_id"],
        execution_id=value["execution_id"],
        format=value["format"],
        role=value["role"],
        location=value["location"],
        generated_at=value["generated_at"],
        analyzed_postings=value["analyzed_postings"],
    )


def _require_execution(service: ExecutionService, execution_id: str) -> dict[str, Any]:
    identifier = _validated_uuid(execution_id, "Execution")
    execution = service.store.get_execution(identifier)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution was not found.")
    return execution


def create_app(
    *,
    database_path: str | Path | None = None,
    reports_directory: str | Path | None = None,
    graph_factory=None,
) -> FastAPI:
    db_path = Path(
        database_path
        or os.getenv("TALENT_MARKET_SCOUT_DB", "data/talent_market_scout.sqlite3")
    )
    report_root = Path(reports_directory or os.getenv("REPORTS_DIRECTORY", "reports"))
    store = SQLiteStore(db_path)
    service_options: dict[str, Any] = {"reports_directory": report_root}
    if graph_factory is not None:
        service_options["graph_factory"] = graph_factory
    execution_service = ExecutionService(store, **service_options)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        execution_service.shutdown()

    app = FastAPI(
        title="Talent Market Scout API",
        version=_package_version(),
        description="HTTP adapter for the existing LangGraph market research workflow.",
        lifespan=lifespan,
    )
    configured_origins = [
        origin.strip()
        for origin in os.getenv(
            "FRONTEND_ORIGINS", "http://localhost:5173"
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=configured_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.state.execution_service = execution_service

    def get_service(request: Request) -> ExecutionService:
        return request.app.state.execution_service

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> Response:
        fields = sorted(
            {
                ".".join(str(part) for part in error.get("loc", ())[1:])
                for error in exc.errors()
            }
        )
        return Response(
            content=APIError(
                error="validation_error",
                detail=(
                    "Invalid request fields: " + ", ".join(filter(None, fields))
                    if fields
                    else "Request validation failed."
                ),
            ).model_dump_json(),
            status_code=422,
            media_type="application/json",
        )

    @app.exception_handler(HTTPException)
    async def http_error_handler(
        _request: Request, exc: HTTPException
    ) -> Response:
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return Response(
            content=APIError(error="request_error", detail=detail).model_dump_json(),
            status_code=exc.status_code,
            media_type="application/json",
        )

    @app.get("/api/health", response_model=HealthResponse)
    def health(
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> HealthResponse:
        if not api.store.health():
            raise HTTPException(status_code=503, detail="Persistence is unavailable.")
        return HealthResponse(status="ok", database="ok")

    @app.post(
        "/api/search",
        response_model=ExecutionAccepted,
        status_code=202,
    )
    def create_search(
        payload: SearchRequest,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> ExecutionAccepted:
        if graph_factory is None:
            try:
                settings = get_settings()
            except ConfigurationError as exc:
                raise HTTPException(
                    status_code=503,
                    detail=f"Backend configuration is invalid: {exc}",
                ) from exc
            if not settings.adzuna_app_id or not settings.adzuna_app_key:
                raise HTTPException(
                    status_code=503,
                    detail="Adzuna API credentials are not configured.",
                )
            if not settings.live_llm_enabled or not settings.google_api_key:
                raise HTTPException(
                    status_code=503,
                    detail="Live Gemini search is not enabled or configured.",
                )
        try:
            execution_id = api.start(payload)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Could not queue search ({type(exc).__name__}).",
            ) from exc
        return ExecutionAccepted(
            execution_id=execution_id,
            status="queued",
            status_url=f"/api/search/{execution_id}",
        )

    @app.get(
        "/api/search/{execution_id}",
        response_model=ExecutionStatus,
    )
    def get_search(
        execution_id: str,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> ExecutionStatus:
        run = _require_execution(api, execution_id)
        return ExecutionStatus(
            execution_id=run["execution_id"],
            status=run["status"],
            stage=run["stage"],
            role=run["role"],
            location=run["location"],
            target_postings=run["target_postings"],
            unique_postings=run["unique_postings"],
            duplicates_removed=run["duplicates_removed"],
            api_calls=run["api_calls"],
            retry_count=run["retry_count"],
            current_batch=run["current_batch"],
            total_batches=run["total_batches"],
            created_at=run["created_at"],
            updated_at=run["updated_at"],
            errors=run["errors"],
            warnings=run["warnings"],
            clarification_questions=run["clarification_questions"],
            events=[
                ExecutionEvent.model_validate(event) for event in run["events"]
            ],
        )

    @app.post(
        "/api/search/{execution_id}/resume",
        response_model=ExecutionAccepted,
        status_code=202,
    )
    def resume_search(
        execution_id: str,
        payload: ResumeRequest,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> ExecutionAccepted:
        run = _require_execution(api, execution_id)
        if run["status"] != "awaiting_input":
            raise HTTPException(
                status_code=409,
                detail="Execution is not waiting for clarification.",
            )
        try:
            api.resume(run["execution_id"], payload.answers)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return ExecutionAccepted(
            execution_id=run["execution_id"],
            status="queued",
            status_url=f"/api/search/{run['execution_id']}",
        )

    @app.get(
        "/api/search/{execution_id}/jobs",
        response_model=JobPage,
    )
    def get_jobs(
        execution_id: str,
        api: Annotated[ExecutionService, Depends(get_service)],
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        location: str | None = Query(default=None, max_length=120),
        company: str | None = Query(default=None, max_length=120),
        skill: str | None = Query(default=None, max_length=100),
        keyword: str | None = Query(default=None, max_length=120),
        minimum_salary: float | None = Query(default=None, ge=0),
        maximum_salary: float | None = Query(default=None, ge=0),
        sort: str = Query(
            default="newest",
            pattern="^(newest|salary_high|salary_low|title)$",
        ),
    ) -> JobPage:
        run = _require_execution(api, execution_id)
        try:
            filters = SearchFilters(
                page=page,
                page_size=page_size,
                location=location,
                company=company,
                skill=skill,
                keyword=keyword,
                minimum_salary=minimum_salary,
                maximum_salary=maximum_salary,
                sort=sort,
            )
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Invalid job filters.") from exc
        total, jobs = api.store.list_jobs(
            run["execution_id"],
            page=filters.page,
            page_size=filters.page_size,
            location=filters.location,
            company=filters.company,
            skill=filters.skill,
            keyword=filters.keyword,
            minimum_salary=filters.minimum_salary,
            maximum_salary=filters.maximum_salary,
            sort=filters.sort,
        )
        return JobPage(
            execution_id=run["execution_id"],
            page=filters.page,
            page_size=filters.page_size,
            total=total,
            jobs=[JobRecord.model_validate(job) for job in jobs],
        )

    @app.get(
        "/api/search/{execution_id}/insights",
        response_model=InsightsResponse,
    )
    def get_insights(
        execution_id: str,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> InsightsResponse:
        run = _require_execution(api, execution_id)
        result = run["result"] or {}
        return InsightsResponse(
            execution_id=run["execution_id"],
            market_statistics=result.get("market_statistics"),
            brief=result.get("final_brief"),
        )

    @app.get("/api/search/{execution_id}/events", response_model=EventsResponse)
    def get_events(
        execution_id: str,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> EventsResponse:
        run = _require_execution(api, execution_id)
        return EventsResponse(
            execution_id=run["execution_id"],
            events=[
                ExecutionEvent.model_validate(event) for event in run["events"]
            ],
        )

    @app.get("/api/search/{execution_id}/reports", response_model=list[ReportSummary])
    def get_execution_reports(
        execution_id: str,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> list[ReportSummary]:
        run = _require_execution(api, execution_id)
        return [
            _report_summary(report)
            for report in api.store.list_reports(execution_id=run["execution_id"])
        ]

    @app.get("/api/reports", response_model=list[ReportSummary])
    def get_reports(
        api: Annotated[ExecutionService, Depends(get_service)],
        limit: int = Query(default=100, ge=1, le=500),
    ) -> list[ReportSummary]:
        return [
            _report_summary(report) for report in api.store.list_reports(limit=limit)
        ]

    @app.get("/api/reports/{report_id}", response_model=ReportContent)
    def get_report(
        report_id: str,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> ReportContent:
        identifier = _validated_uuid(report_id, "Report")
        report = api.store.get_report(identifier)
        if report is None:
            raise HTTPException(status_code=404, detail="Report was not found.")
        return ReportContent(**report)

    @app.get("/api/reports/{report_id}/download")
    def download_report(
        report_id: str,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> Response:
        identifier = _validated_uuid(report_id, "Report")
        report = api.store.get_report(identifier)
        if report is None:
            raise HTTPException(status_code=404, detail="Report was not found.")
        extension = "json" if report["format"] == "json" else "md"
        safe_role = re.sub(r"[^a-zA-Z0-9-]+", "-", report["role"]).strip("-")
        safe_location = re.sub(
            r"[^a-zA-Z0-9-]+", "-", report["location"]
        ).strip("-")
        filename = f"market-brief-{safe_role}-{safe_location}.{extension}"
        media_type = (
            "application/json" if extension == "json" else "text/markdown; charset=utf-8"
        )
        return Response(
            content=report["content"],
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/reports/{report_id}/pdf")
    def download_report_pdf(
        report_id: str,
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> Response:
        identifier = _validated_uuid(report_id, "Report")
        report = api.store.get_report(identifier)
        if report is None:
            raise HTTPException(status_code=404, detail="Report was not found.")
        if report["format"] == "json":
            reports = api.store.list_reports(execution_id=report["execution_id"])
            markdown_summary = next(
                (item for item in reports if item["format"] == "markdown"),
                None,
            )
            if markdown_summary is None:
                raise HTTPException(
                    status_code=404,
                    detail="A Markdown report is not available for PDF export.",
                )
            markdown_report = api.store.get_report(markdown_summary["report_id"])
            if markdown_report is None:
                raise HTTPException(
                    status_code=404,
                    detail="A Markdown report is not available for PDF export.",
                )
            report = markdown_report
        pdf_content = render_markdown_pdf(
            report["content"],
            title=f"Talent Market Brief: {report['role']} in {report['location']}",
        )
        safe_role = re.sub(r"[^a-zA-Z0-9-]+", "-", report["role"]).strip("-")
        safe_location = re.sub(
            r"[^a-zA-Z0-9-]+", "-", report["location"]
        ).strip("-")
        filename = f"market-brief-{safe_role}-{safe_location}.pdf"
        return Response(
            content=pdf_content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/dashboard/summary", response_model=DashboardSummary)
    def dashboard_summary(
        api: Annotated[ExecutionService, Depends(get_service)],
    ) -> DashboardSummary:
        executions = api.store.dashboard_executions()
        completed = [item for item in executions if item["status"] == "completed"]
        salary_totals: dict[str, list[float]] = {}
        locations: dict[str, int] = {}
        roles: dict[str, int] = {}
        skills: dict[str, int] = {}
        for run in completed:
            locations[run["location"]] = (
                locations.get(run["location"], 0) + run["unique_postings"]
            )
            roles[run["role"]] = roles.get(run["role"], 0) + run["unique_postings"]
            result = run.get("result") or {}
            statistics = result.get("market_statistics") or {}
            compensation = statistics.get("compensation") or {}
            for observation in compensation.get("observations", []):
                currency = observation.get("currency")
                amount = observation.get("representative_annual_salary")
                if currency and isinstance(amount, (float, int)):
                    salary_totals.setdefault(currency, []).append(float(amount))
            for item in (statistics.get("skills") or {}).get("skills", []):
                name = item.get("skill")
                count = item.get("posting_count", 0)
                if name and isinstance(count, int):
                    skills[name] = skills.get(name, 0) + count

        recent_activity = [
            ActivitySummary(
                execution_id=item["execution_id"],
                role=item["role"],
                location=item["location"],
                status=item["status"],
                stage=item["stage"],
                unique_postings=item["unique_postings"],
                created_at=item["created_at"],
            )
            for item in executions[:10]
        ]
        latest_reports = [
            _report_summary(report)
            for report in api.store.list_reports(limit=10)
        ]
        return DashboardSummary(
            total_executions=api.store.execution_count(),
            completed_executions=len(completed),
            total_unique_postings=api.store.distinct_job_count(),
            average_salary_by_currency={
                currency: sum(amounts) / len(amounts)
                for currency, amounts in salary_totals.items()
                if amounts
            },
            top_locations=[
                {"location": name, "postings": count}
                for name, count in sorted(
                    locations.items(), key=lambda item: (-item[1], item[0].casefold())
                )[:10]
            ],
            role_distribution=[
                {"role": name, "postings": count}
                for name, count in sorted(
                    roles.items(), key=lambda item: (-item[1], item[0].casefold())
                )[:10]
            ],
            top_skills=[
                {"skill": name, "postings": count}
                for name, count in sorted(
                    skills.items(), key=lambda item: (-item[1], item[0].casefold())
                )[:10]
            ],
            recent_activity=recent_activity,
            latest_reports=latest_reports,
        )

    @app.get("/api/settings", response_model=SettingsResponse)
    def settings_status() -> SettingsResponse:
        try:
            settings = get_settings()
        except ConfigurationError as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Backend configuration is invalid: {exc}",
            ) from exc
        return SettingsResponse(
            app_name="Talent Market Scout",
            version=_package_version(),
            api_status="ok",
            adzuna_configured=bool(
                settings.adzuna_app_id and settings.adzuna_app_key
            ),
            llm_configured=bool(settings.google_api_key),
            live_llm_enabled=settings.live_llm_enabled,
            llm_model=settings.google_model,
            default_country=settings.adzuna_default_country,
            persistence="sqlite",
            checkpointing="in-memory",
        )

    return app


app = create_app()
