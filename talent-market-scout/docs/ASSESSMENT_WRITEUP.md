# Talent Market Scout — Technical Assessment

## Architecture

Talent Market Scout is built as a LangGraph `StateGraph` with a typed
`TalentScoutState`. The graph separates intake, search planning, tool execution,
deduplication and relevance checks, analysis, statistics, and report export into
focused nodes. Explicit state makes data passed between those steps inspectable.
Conditional edges handle clarification and search broadening in the graph rather
than hiding those decisions in one large agent prompt. Search and analysis budgets
bound repeated work. Python calculates counts, recency, salary percentiles, and
evidence links; Pydantic schemas validate analysis contracts and the final brief.

## Human-in-the-loop

Intake detects a missing or overly broad role or location. When clarification is
needed, the clarification node calls LangGraph `interrupt()` with structured
questions. The API displays those questions and accepts answers, then resumes the
same execution using `Command(resume=...)` and the same thread ID. An
`InMemorySaver` checkpointer supports this pause/resume flow during the running
process. It is intentionally simple, but the checkpoint and resume handle are
lost if the server restarts.

## Failure modes and limitations

The workflow depends on external job-search and model providers for live retrieval
and some narrative/skill analysis. Missing credentials, rate limits, provider
errors, malformed results, and thin or stale posting sets can lead to partial or
empty evidence. Search retries are bounded, valid postings are retained when
possible, and the report surfaces warnings rather than inventing missing market
facts. Currency conversion requires verified rates; salary statistics exclude
records with unknown periods or unsupported conversions. Job postings measure
observed advertised demand, not candidate supply or actual hiring outcomes.
Synthetic sample reports demonstrate the workflow only and are not market
evidence. The latest attached India brief contains zero relevant postings and a
Google rate-limit warning, so it should not be presented as a market finding.

## What I would build next

I would replace in-memory graph checkpoints with durable, execution-scoped
checkpoint storage so clarification can resume after a process restart. Next I
would add provider freshness and coverage metrics, persist provenance through
every transformation, and improve integration tests around partial failures and
resume behavior. Before using the product for real hiring decisions, I would
validate live retrieval quality across locations and job sources and make the
evidence thresholds configurable only where their impact is documented.
