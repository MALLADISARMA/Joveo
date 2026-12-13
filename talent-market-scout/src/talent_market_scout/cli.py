"""Command-line interface for Talent Market Scout."""

import argparse
import sys
import uuid
from collections.abc import Sequence
from pathlib import Path

from .config import ConfigurationError, get_settings
from .graph.builder import build_talent_scout_graph
from .graph.state import create_initial_state


def _text_argument(value: str) -> str:
    text = " ".join(value.strip().split())
    if len(text) < 2:
        raise argparse.ArgumentTypeError("value must contain at least 2 characters")
    if len(text) > 120:
        raise argparse.ArgumentTypeError("value must contain at most 120 characters")
    return text


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m talent_market_scout",
        description="Run evidence-backed Talent Market Scout analysis.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run", help="Start a job discovery and analysis run")
    run.add_argument("--role", required=True, type=_text_argument, help="Job role")
    run.add_argument("--location", required=True, type=_text_argument, help="City or region")
    run.add_argument(
        "--max-results",
        type=int,
        default=50,
        metavar="N",
        help="Maximum/relevant posting target (1-500)",
    )
    run.add_argument(
        "--format",
        choices=("json", "markdown", "both"),
        default="both",
        help="Report format to write",
    )
    run.add_argument(
        "--output",
        type=Path,
        default=Path("reports"),
        help="Output directory",
    )
    run.add_argument(
        "--thread-id",
        default=None,
        help="Checkpoint thread identifier for this run",
    )
    return parser


def _validate_run_arguments(args: argparse.Namespace) -> str | None:
    if not 1 <= args.max_results <= 500:
        return "--max-results must be between 1 and 500."
    if args.output.exists() and not args.output.is_dir():
        return f"--output is not a directory: {args.output}"
    return None


def _validate_live_configuration() -> str | None:
    try:
        settings = get_settings()
    except ConfigurationError as exc:
        return f"Configuration error: {exc}"
    if not settings.adzuna_app_id or not settings.adzuna_app_key:
        return (
            "Adzuna credentials are missing. Set ADZUNA_APP_ID and "
            "ADZUNA_APP_KEY in .env."
        )
    if not settings.live_llm_enabled:
        return (
            "Live search is disabled. Set LIVE_LLM_ENABLED=true and configure "
            "GOOGLE_API_KEY in .env."
        )
    if not settings.google_api_key:
        return "GOOGLE_API_KEY is missing. Set it in .env for live LLM analysis."
    if settings.llm_provider.lower() != "google":
        return "Only the Google LLM provider is configured for this release."
    return None


def run_command(args: argparse.Namespace) -> int:
    validation_error = _validate_run_arguments(args)
    if validation_error:
        print(f"Error: {validation_error}", file=sys.stderr)
        return 2

    configuration_error = _validate_live_configuration()
    if configuration_error:
        print(f"Error: {configuration_error}", file=sys.stderr)
        return 2

    formats = (
        ["json", "markdown"]
        if args.format == "both"
        else [args.format]
    )
    thread_id = args.thread_id or f"cli-{uuid.uuid4()}"
    state = create_initial_state(
        f"{args.role}, {args.location}",
        role=args.role,
        location=args.location,
    )
    state["target_postings"] = args.max_results
    state["minimum_postings"] = args.max_results
    state["report_formats"] = formats
    state["thread_id"] = thread_id

    print(f"Starting Talent Market Scout: {args.role} in {args.location}")
    print(f"Target: {args.max_results} relevant postings")
    print(f"Output: {args.output.resolve()}")

    try:
        graph = build_talent_scout_graph(report_directory=args.output)
        result = graph.invoke(
            state,
            config={"configurable": {"thread_id": thread_id}},
        )
    except ConfigurationError as exc:
        print(f"Error: invalid configuration: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(
            f"Error: the workflow stopped unexpectedly ({type(exc).__name__}).",
            file=sys.stderr,
        )
        return 1

    if "__interrupt__" in result:
        print(
            "Clarification required. This CLI request was too ambiguous.",
            file=sys.stderr,
        )
        print(
            "Checkpoint thread: "
            f"{thread_id}",
            file=sys.stderr,
        )
        return 3

    relevant_count = int(result.get("relevant_posting_count", 0))
    search_status = str(result.get("search_status", "unknown"))
    print(f"Search status: {search_status}")
    print(f"Relevant unique postings: {relevant_count}")

    if relevant_count == 0:
        error = result.get("last_search_error")
        if error:
            print(f"Error: {error}", file=sys.stderr)
        else:
            print("Error: no relevant postings were found.", file=sys.stderr)
        return 1

    if result.get("report_json_path"):
        print(f"JSON report: {result['report_json_path']}")
    if result.get("report_markdown_path"):
        print(f"Markdown report: {result['report_markdown_path']}")

    for note in result.get("run_notes", [])[-5:]:
        print(f"Note: {note}")
    if result.get("last_search_error"):
        print(f"Warning: {result['last_search_error']}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return run_command(args)
    parser.print_help()
    return 2
