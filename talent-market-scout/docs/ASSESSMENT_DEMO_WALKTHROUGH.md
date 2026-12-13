# Assessment demo walkthrough (2–3 minutes)

## Setup

From `E:\joveo\talent-market-scout`, activate `.venv` and start the API:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn talent_market_scout.api.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
Set-Location E:\joveo\talent-market-scout\frontend
npm run dev
```

For a live search, configure the required provider credentials first. Do not expose
`.env` or record credential values. The saved files in `samples/` are synthetic
offline examples, not live-search output.

## Spoken walkthrough

“This is Talent Market Scout. The workflow is a LangGraph `StateGraph`, and its
`TalentScoutState` keeps the request, clarification answers, search plan, postings,
analysis results, and report data explicit. I separated intake, retrieval, analysis,
and reporting into nodes so the routing and state changes are easy to inspect.

I’ll submit a deliberately broad request: Engineer, Texas. The intake node decides
that the role and location need clarification. It pauses with LangGraph’s
`interrupt()` and returns the questions to the UI. I’ll answer Software and Austin.
The API resumes that same execution with `Command(resume=...)`, using the same
thread ID. The graph uses `InMemorySaver`, so this works while the process remains
alive; a server restart would lose the checkpoint.

Next, the graph builds a search plan and exposes the jobs provider as a LangChain
`@tool`. When the model is enabled, it can request that tool; a guard validates the
call before `ToolNode` executes it. After retrieval, a conditional edge either
continues when the posting target is met or broadens the search, within retry and
tool-call limits.

Python calculates numerical statistics, while Pydantic models validate the
analysis and final brief. If retrieval is empty or a provider is rate-limited, the
report should say the evidence is insufficient rather than inventing a salary or
skill finding. The saved examples are synthetic fixtures to demonstrate this
workflow; they are not live market evidence.”

## Code to show

- `src/talent_market_scout/graph/state.py` — typed workflow state
- `src/talent_market_scout/graph/intake.py` — clarification and `interrupt()`
- `src/talent_market_scout/graph/builder.py` — nodes, conditional edges, checkpointer
- `src/talent_market_scout/graph/search_nodes.py` — guarded tool calling
- `src/talent_market_scout/schemas/brief.py` — validated report schema

Record the screen while speaking this script, then upload the recording yourself
to the requested unlisted YouTube, Loom, or Drive destination.
