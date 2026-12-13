import {
  Activity,
  AlertCircle,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  BriefcaseBusiness,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  FileJson,
  FileText,
  Filter,
  LayoutDashboard,
  LoaderCircle,
  Menu,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  X,
  Zap,
} from 'lucide-react'
import {
  createContext,
  lazy,
  Suspense,
  useCallback,
  type FormEvent,
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'
import {
  BrowserRouter,
  Link,
  NavLink,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useSearchParams,
} from 'react-router-dom'
import {
  getDashboardSummary,
  getExecution,
  getHealth,
  getInsights,
  getJobs,
  getReport,
  getReports,
  getSettings,
  reportDownloadUrl,
  reportPdfDownloadUrl,
  resumeExecution,
  startSearch,
} from './api'
import type {
  DashboardSummary,
  ExecutionStatus,
  InsightsResponse,
  JobFilters,
  JobPage,
  ReportContent,
  ReportSummary,
  SettingsResponse,
} from './types'

const RoleDistributionChart = lazy(
  () => import('./Charts').then((module) => ({ default: module.RoleDistributionChart })),
)
const PostingRecencyChart = lazy(
  () => import('./Charts').then((module) => ({ default: module.PostingRecencyChart })),
)

interface ScoutContextValue {
  activeExecutionId: string
  setActiveExecutionId: (id: string) => void
  summary: DashboardSummary | null
  refreshSummary: () => void
}

const ScoutContext = createContext<ScoutContextValue | null>(null)

function useScout(): ScoutContextValue {
  const value = useContext(ScoutContext)
  if (!value) throw new Error('Scout context is unavailable.')
  return value
}

function AppLayout() {
  const [activeExecutionId, setActiveExecutionId] = useState(
    () => window.localStorage.getItem('talent-scout-active-execution') ?? '',
  )
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [summaryError, setSummaryError] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const location = useLocation()

  const refreshSummary = useCallback(() => {
    getDashboardSummary()
      .then((value) => {
        setSummary(value)
        setSummaryError('')
      })
      .catch((error: Error) => setSummaryError(error.message))
  }, [])

  useEffect(() => {
    window.localStorage.setItem('talent-scout-active-execution', activeExecutionId)
  }, [activeExecutionId])

  useEffect(() => {
    refreshSummary()
    const timer = window.setInterval(refreshSummary, 15000)
    return () => window.clearInterval(timer)
  }, [refreshSummary])

  const context = useMemo(
    () => ({ activeExecutionId, setActiveExecutionId, summary, refreshSummary }),
    [activeExecutionId, summary, refreshSummary],
  )
  const title =
    navigationItems.find((item) => item.path === location.pathname)?.label ??
    'Overview'

  return (
    <ScoutContext.Provider value={context}>
      <div className="app-shell">
        <aside className={`sidebar ${menuOpen ? 'open' : ''}`}>
          <Link className="brand" to="/" onClick={() => setMenuOpen(false)}>
            <span className="brand-mark"><BriefcaseBusiness size={19} /></span>
            <span>
              <span className="brand-title">Talent Market Scout</span>
              <span className="brand-caption">MARKET INTELLIGENCE</span>
            </span>
          </Link>
          <div className="nav-caption">Workspace</div>
          <nav className="nav-list" aria-label="Main navigation">
            {navigationItems.map(({ label, path, Icon }) => (
              <NavLink
                key={path}
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
                to={path}
                end={path === '/'}
                onClick={() => setMenuOpen(false)}
              >
                <Icon size={16} strokeWidth={1.8} />
                <span>{label}</span>
              </NavLink>
            ))}
          </nav>
          <div className="sidebar-bottom">
            <div className="api-mini-card">
              <div className="api-mini-title">Backend connection</div>
              <div className="api-mini-sub">
                <span className="status-dot" /> {summary ? 'API reachable' : 'Checking API'}
              </div>
            </div>
            <div className="sidebar-foot">Talent Market Scout · Phase 5</div>
          </div>
        </aside>
        <div className="main-column">
          <header className="topbar">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <button
                aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
                className="mobile-menu"
                onClick={() => setMenuOpen((open) => !open)}
                type="button"
              >
                {menuOpen ? <X size={19} /> : <Menu size={19} />}
              </button>
              <div className="breadcrumb">Talent Market Scout <span aria-hidden="true">/</span> {title}</div>
            </div>
            <div className="topbar-right">
              <span className="topbar-label">Evidence-backed hiring intelligence</span>
              <span className="avatar" aria-label="Talent Market Scout">TS</span>
            </div>
          </header>
          <main className="main-content">
            {summaryError && (
              <div className="error-banner" role="alert">
                <AlertCircle size={15} /> {summaryError}
              </div>
            )}
            <Outlet />
          </main>
        </div>
      </div>
    </ScoutContext.Provider>
  )
}

const navigationItems = [
  { label: 'Overview', path: '/', Icon: LayoutDashboard },
  { label: 'Run discovery', path: '/search', Icon: Search },
  { label: 'Job explorer', path: '/explorer', Icon: BriefcaseBusiness },
  { label: 'Market intelligence', path: '/insights', Icon: BarChart3 },
  { label: 'Execution monitor', path: '/monitor', Icon: Activity },
  { label: 'Reports', path: '/reports', Icon: FileText },
  { label: 'Settings', path: '/settings', Icon: Settings },
]

function PageHeading({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow: string
  title: string
  description: string
  actions?: ReactNode
}) {
  return (
    <div className="page-heading">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1>{title}</h1>
        <p className="page-description">{description}</p>
      </div>
      {actions && <div className="heading-actions">{actions}</div>}
    </div>
  )
}

function Card({
  title,
  subtitle,
  children,
  action,
  className = '',
}: {
  title: string
  subtitle?: string
  children: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <section className={`card card-pad ${className}`}>
      <div className="card-head">
        <div>
          <div className="card-title">{title}</div>
          {subtitle && <div className="card-subtitle">{subtitle}</div>}
        </div>
        {action}
      </div>
      {children}
    </section>
  )
}

function EmptyState({
  icon,
  title,
  detail,
  action,
}: {
  icon: ReactNode
  title: string
  detail: string
  action?: ReactNode
}) {
  return (
    <div className="empty-state">
      <div className="empty-icon">{icon}</div>
      <div className="empty-title">{title}</div>
      <div>{detail}</div>
      {action && <div style={{ marginTop: 14 }}>{action}</div>}
    </div>
  )
}

function StatCard({
  label,
  value,
  note,
  icon,
}: {
  label: string
  value: string | number
  note: string
  icon: ReactNode
}) {
  return (
    <div className="card stat-card">
      <div className="stat-top">
        <span>{label}</span><span className="stat-icon">{icon}</span>
      </div>
      <div className="stat-value">{value}</div>
      <div className="stat-note">{note}</div>
    </div>
  )
}

function OverviewPage() {
  const { summary, refreshSummary } = useScout()

  return (
    <>
      <PageHeading
        eyebrow="Market intelligence workspace"
        title="Overview"
        description="A live snapshot of your job discovery and market research activity."
        actions={
          <>
            <button type="button" className="button" onClick={refreshSummary}>
              <Activity size={14} /> Refresh
            </button>
            <Link to="/search" className="button button-primary">
              <Search size={14} /> New discovery
            </Link>
          </>
        }
      />
      <div className="stats-grid">
        <StatCard label="Total executions" value={summary?.total_executions ?? '—'} note="All recorded discovery runs" icon={<Zap size={15} />} />
        <StatCard label="Completed analyses" value={summary?.completed_executions ?? '—'} note="Runs with completed market analysis" icon={<CheckCircle2 size={15} />} />
        <StatCard label="Unique postings" value={summary?.total_unique_postings ?? '—'} note="Deduplicated saved job records" icon={<BriefcaseBusiness size={15} />} />
        <StatCard label="Skills identified" value={summary?.top_skills.length ?? '—'} note="Across completed analyses" icon={<Sparkles size={15} />} />
      </div>
      <div className="dashboard-grid">
        <Card title="Posting demand by role" subtitle="Observed postings from completed searches">
          {summary?.role_distribution.length ? (
            <div className="chart-wrap">
              <Suspense fallback={<div className="chart-empty">Loading chart…</div>}>
                <RoleDistributionChart data={summary.role_distribution.slice(0, 7)} />
              </Suspense>
            </div>
          ) : <EmptyState icon={<BarChart3 size={18} />} title="No completed searches yet" detail="Run a discovery to see role-level posting demand." action={<Link className="button button-primary" to="/search">Start a search</Link>} />}
        </Card>
        <Card title="Most requested skills" subtitle="Skills evidenced in analyzed job descriptions">
          {summary?.top_skills.length ? (
            <div className="skill-bars">
              {summary.top_skills.slice(0, 6).map((skill) => {
                const max = Math.max(...summary.top_skills.map((item) => item.postings), 1)
                return (
                  <div className="skill-row" key={skill.skill}>
                    <span className="skill-name" title={skill.skill}>{skill.skill}</span>
                    <span className="skill-track"><span className="skill-fill" style={{ width: `${(skill.postings / max) * 100}%` }} /></span>
                    <span className="skill-count">{skill.postings}</span>
                  </div>
                )
              })}
            </div>
          ) : <EmptyState icon={<Sparkles size={18} />} title="No skills analyzed yet" detail="Skill data appears after a discovery finishes analysis." />}
        </Card>
      </div>
      <div className="dashboard-grid equal">
        <Card title="Recent execution activity" subtitle="Latest discovery workflow statuses" action={<Link className="button button-quiet" to="/monitor">View monitor <ArrowRight size={13} /></Link>}>
          {summary?.recent_activity.length ? (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Search</th><th>Status</th><th>Postings</th><th>Stage</th></tr></thead>
                <tbody>
                  {summary.recent_activity.slice(0, 5).map((run) => (
                    <tr key={run.execution_id}>
                      <td><div className="table-primary">{run.role}</div><div className="table-secondary">{run.location} · {formatDate(run.created_at)}</div></td>
                      <td><StatusBadge status={run.status} /></td>
                      <td>{run.unique_postings}</td>
                      <td>{run.stage || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <EmptyState icon={<Activity size={18} />} title="Nothing to show" detail="Your recent discovery runs will appear here." />}
        </Card>
        <Card title="Recent reports" subtitle="Generated market brief exports" action={<Link className="button button-quiet" to="/reports">All reports <ArrowRight size={13} /></Link>}>
          {summary?.latest_reports.length ? (
            <div className="report-list">
              {summary.latest_reports.slice(0, 4).map((report) => <ReportRow key={report.report_id} report={report} compact />)}
            </div>
          ) : <EmptyState icon={<FileText size={18} />} title="No reports generated" detail="JSON and Markdown briefs are saved after a successful run." />}
        </Card>
      </div>
    </>
  )
}

function StatusBadge({ status }: { status: string }) {
  const className =
    status === 'completed'
      ? 'badge-success'
      : status === 'failed'
        ? 'badge-error'
        : status === 'awaiting_input'
          ? 'badge-warning'
          : ''
  return <span className={`badge ${className}`}>{status.replaceAll('_', ' ')}</span>
}

function SearchPage() {
  const { setActiveExecutionId } = useScout()
  const navigate = useNavigate()
  const [role, setRole] = useState('')
  const [location, setLocation] = useState('')
  const [maxResults, setMaxResults] = useState('30')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    const maximum = Number(maxResults)
    if (!role.trim() || !location.trim()) {
      setError('Enter both a job role and a location to start discovery.')
      return
    }
    if (!Number.isInteger(maximum) || maximum < 1 || maximum > 100) {
      setError('Maximum postings must be a whole number from 1 to 100.')
      return
    }
    setLoading(true)
    try {
      const accepted = await startSearch({
        role: role.trim(),
        location: location.trim(),
        max_results: maximum,
      })
      setActiveExecutionId(accepted.execution_id)
      navigate('/monitor')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not start this search.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <PageHeading eyebrow="Discovery" title="Start a job search" description="Run the existing LangGraph workflow against live job-market data." />
      {error && <div className="error-banner" role="alert"><AlertCircle size={15} /> {error}</div>}
      <div className="search-layout">
        <Card title="Search parameters" subtitle="Configure the role, geography, and result target">
          <form onSubmit={submit} noValidate>
            <div className="form-grid">
              <label className="form-field">
                <span className="form-label">Job role</span>
                <input className="input" placeholder="e.g. Software Engineer" value={role} onChange={(event) => setRole(event.target.value)} maxLength={120} required />
              </label>
              <label className="form-field">
                <span className="form-label">Location</span>
                <input className="input" placeholder="e.g. India or Bangalore" value={location} onChange={(event) => setLocation(event.target.value)} maxLength={120} required />
              </label>
              <label className="form-field">
                <span className="form-label">Maximum postings</span>
                <input className="input" type="number" min={1} max={100} step={1} value={maxResults} onChange={(event) => setMaxResults(event.target.value)} required />
                <span className="form-hint">Choose from 1 to 100 postings per search.</span>
              </label>
            </div>
            <div className="form-actions">
              <button className="button button-primary" type="submit" disabled={loading}>
                {loading ? <LoaderCircle className="spin" size={14} /> : <Search size={14} />}
                {loading ? 'Queueing search…' : 'Start discovery'}
              </button>
            </div>
          </form>
        </Card>
        <Card title="What this run does" subtitle="The UI sends the request to the existing backend workflow">
          <div className="timeline">
            {[
              ['Search and deduplicate', 'Fetch job postings and remove duplicate records across queries.'],
              ['Analyze the market', 'Calculate demand and salary insights, then extract evidence-backed skills.'],
              ['Generate reports', 'Save structured JSON and readable Markdown reports for this execution.'],
            ].map(([label, detail], index) => (
              <div className="timeline-item" key={label}>
                <span className="timeline-marker" />
                <div><div className="timeline-message"><strong>{index + 1}. {label}</strong></div><div className="timeline-meta">{detail}</div></div>
              </div>
            ))}
          </div>
          <div className="error-banner" style={{ marginTop: 14, marginBottom: 0 }}>
            <ShieldCheck size={15} /> Live execution requires configured Adzuna credentials and live Gemini access on the backend.
          </div>
        </Card>
      </div>
    </>
  )
}

function useSelectedExecution() {
  const { activeExecutionId, setActiveExecutionId, summary } = useScout()
  const available = summary?.recent_activity ?? []
  const validActive = available.some((item) => item.execution_id === activeExecutionId)
  const executionId = validActive
    ? activeExecutionId
    : available[0]?.execution_id ?? activeExecutionId
  return { executionId, setActiveExecutionId, available }
}

function ExecutionMonitorPage() {
  const { executionId, available, setActiveExecutionId } = useSelectedExecution()
  const { refreshSummary } = useScout()
  const [statusRecord, setStatusRecord] = useState<{
    executionId: string
    status: ExecutionStatus
  } | null>(null)
  const [error, setError] = useState('')
  const [answerDraft, setAnswerDraft] = useState<Record<string, string>>({})
  const [resuming, setResuming] = useState(false)
  const status =
    statusRecord?.executionId === executionId ? statusRecord.status : null

  useEffect(() => {
    let cancelled = false
    let timer = 0
    async function poll() {
      if (!executionId) return
      try {
        const current = await getExecution(executionId)
        if (cancelled) return
        setStatusRecord({ executionId, status: current })
        setError('')
        if (current.status === 'queued' || current.status === 'running') {
          timer = window.setTimeout(poll, 1800)
        } else {
          refreshSummary()
        }
      } catch (reason) {
        if (cancelled) return
        setError(reason instanceof Error ? reason.message : 'Could not load execution status.')
      }
    }
    void poll()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [executionId, refreshSummary])

  const answers = Object.fromEntries(
    (status?.clarification_questions ?? []).map((question) => [
      question.field,
      answerDraft[question.field] ?? '',
    ]),
  )

  async function submitAnswers(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!executionId) return
    setError('')
    setResuming(true)
    try {
      await resumeExecution(executionId, answers)
      setStatusRecord((current) => current && current.executionId === executionId
        ? { ...current, status: { ...current.status, status: 'queued' } }
        : current)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not resume execution.')
    } finally {
      setResuming(false)
    }
  }

  return (
    <>
      <PageHeading eyebrow="Workflow" title="Execution monitor" description="Follow real LangGraph stages, search counts, retries, and clarification requests." actions={available.length ? (
        <label className="form-field" style={{ minWidth: 210 }}>
          <span className="form-label">Execution</span>
          <select className="select" value={executionId} onChange={(event) => setActiveExecutionId(event.target.value)}>
            {available.map((item) => <option value={item.execution_id} key={item.execution_id}>{item.role} · {item.location} · {formatDate(item.created_at)}</option>)}
          </select>
        </label>
      ) : undefined} />
      {error && <div className="error-banner" role="alert"><AlertCircle size={15} /> {error}</div>}
      {!executionId ? (
        <Card title="No execution selected">
          <EmptyState icon={<Activity size={19} />} title="Start a discovery to monitor its workflow" detail="Execution stages and progress will appear here as the backend runs." action={<Link className="button button-primary" to="/search">Start a search</Link>} />
        </Card>
      ) : !status ? (
        <Card title="Loading execution"><div className="skeleton" style={{ height: 110 }} /></Card>
      ) : (
        <>
          <div className="dashboard-grid">
            <Card title={`${status.role} · ${status.location}`} subtitle={`Execution ${status.execution_id}`}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 9, marginBottom: 13 }}><StatusBadge status={status.status} /> <span className="card-subtitle" style={{ margin: 0 }}>Current stage: {status.stage}</span></div>
              <div className="progress-track"><div className="progress-fill" style={{ width: progressWidth(status) }} /></div>
              <div className="run-summary">
                <div className="run-metric"><span>Unique postings</span><strong>{status.unique_postings}</strong></div>
                <div className="run-metric"><span>Duplicates removed</span><strong>{status.duplicates_removed}</strong></div>
                <div className="run-metric"><span>Adzuna API calls</span><strong>{status.api_calls}</strong></div>
                <div className="run-metric"><span>Search retries</span><strong>{status.retry_count}</strong></div>
                <div className="run-metric"><span>Analysis batches</span><strong>{status.current_batch}/{status.total_batches || '—'}</strong></div>
                <div className="run-metric"><span>Target postings</span><strong>{status.target_postings}</strong></div>
              </div>
              <div className="card-subtitle">Started {formatDate(status.created_at)} · Updated {formatDate(status.updated_at)}</div>
            </Card>
            <Card title="Workflow event stream" subtitle="Stages reported by the running graph">
              {status.events.length ? (
                <div className="timeline">
                  {[...status.events].reverse().map((event) => (
                    <div className="timeline-item" key={event.event_id}>
                      <span className="timeline-marker" />
                      <div><div className="timeline-message">{event.message}</div><div className="timeline-meta">{event.stage} · {formatDate(event.created_at)}</div></div>
                    </div>
                  ))}
                </div>
              ) : <div className="empty-state">Waiting for the first workflow event…</div>}
            </Card>
          </div>
          {status.errors.map((message, index) => <div className="error-banner" role="alert" key={`${index}-${message}`}><AlertCircle size={15} /> {message}</div>)}
          {status.warnings.map((message, index) => <div className="error-banner" key={`${index}-${message}`} style={{ color: '#946a24', borderColor: '#f1dfb8', background: '#fffbf0' }}><AlertCircle size={15} /> {message}</div>)}
          {status.status === 'awaiting_input' && (
            <Card title="Clarification required" subtitle="Answer the workflow questions to resume this execution.">
              <form onSubmit={submitAnswers}>
                <div className="form-grid">
                  {status.clarification_questions.map((question) => (
                    <label className="form-field" key={question.field}>
                      <span className="form-label">{question.question}</span>
                      <input className="input" required maxLength={240} value={answers[question.field] ?? ''} onChange={(event) => setAnswerDraft((current) => ({ ...current, [question.field]: event.target.value }))} />
                    </label>
                  ))}
                </div>
                <div className="form-actions"><button type="submit" className="button button-primary" disabled={resuming}>{resuming ? <LoaderCircle size={14} /> : <ArrowRight size={14} />} Resume workflow</button></div>
              </form>
            </Card>
          )}
          {status.status === 'completed' && <div className="error-banner success-banner"><CheckCircle2 size={15} /> Discovery and analysis completed. Reports are available in <Link to="/reports" style={{ textDecoration: 'underline', fontWeight: 700 }}>Reports</Link>.</div>}
        </>
      )}
    </>
  )
}

function progressWidth(status: ExecutionStatus): string {
  if (status.status === 'completed') return '100%'
  if (status.status === 'failed') return '100%'
  if (status.status === 'awaiting_input') return '68%'
  const knownStages = Math.min(status.events.length * 7, 92)
  return `${Math.max(knownStages, status.status === 'running' ? 8 : 3)}%`
}

const emptyFilters: JobFilters = {
  page: 1,
  page_size: 20,
  location: '',
  company: '',
  skill: '',
  keyword: '',
  minimum_salary: '',
  maximum_salary: '',
  sort: 'newest',
}

function JobExplorerPage() {
  const { executionId, available, setActiveExecutionId } = useSelectedExecution()
  const [filters, setFilters] = useState<JobFilters>(emptyFilters)
  const [draft, setDraft] = useState<JobFilters>(emptyFilters)
  const [resultRecord, setResultRecord] = useState<{
    executionId: string
    filtersKey: string
    result: JobPage
  } | null>(null)
  const [error, setError] = useState('')
  const filtersKey = JSON.stringify(filters)
  const result =
    resultRecord?.executionId === executionId &&
    resultRecord.filtersKey === filtersKey
      ? resultRecord.result
      : null

  useEffect(() => {
    let cancelled = false
    if (!executionId) return
    getJobs(executionId, filters)
      .then((value) => { if (!cancelled) { setResultRecord({ executionId, filtersKey, result: value }); setError('') } })
      .catch((reason: Error) => { if (!cancelled) setError(reason.message) })
    return () => { cancelled = true }
  }, [executionId, filters, filtersKey])

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFilters({ ...draft, page: 1 })
  }

  return (
    <>
      <PageHeading eyebrow="Discovery data" title="Job explorer" description="Filter and inspect saved, deduplicated job postings from an execution." actions={available.length ? (
        <label className="form-field" style={{ minWidth: 220 }}>
          <span className="form-label">Execution</span>
          <select className="select" value={executionId} onChange={(event) => setActiveExecutionId(event.target.value)}>
            {available.map((item) => <option value={item.execution_id} key={item.execution_id}>{item.role} · {item.location} · {formatDate(item.created_at)}</option>)}
          </select>
        </label>
      ) : undefined} />
      {error && <div className="error-banner" role="alert"><AlertCircle size={15} /> {error}</div>}
      {!executionId ? <Card title="No job data yet"><EmptyState icon={<BriefcaseBusiness size={19} />} title="Run a discovery first" detail="Collected job postings will be searchable here." action={<Link className="button button-primary" to="/search">Start discovery</Link>} /></Card> : (
        <Card title="Collected job postings" subtitle={result ? `${result.total} matching records` : 'Loading saved postings…'}>
          <form className="filter-row" onSubmit={applyFilters}>
            <label className="form-field"><span className="form-label">Keyword</span><input className="input" placeholder="Title or description" value={draft.keyword} onChange={(event) => setDraft({ ...draft, keyword: event.target.value })} /></label>
            <label className="form-field"><span className="form-label">Location</span><input className="input" placeholder="City or region" value={draft.location} onChange={(event) => setDraft({ ...draft, location: event.target.value })} /></label>
            <label className="form-field"><span className="form-label">Company</span><input className="input" placeholder="Employer name" value={draft.company} onChange={(event) => setDraft({ ...draft, company: event.target.value })} /></label>
            <label className="form-field"><span className="form-label">Skill</span><input className="input" placeholder="e.g. Python" value={draft.skill} onChange={(event) => setDraft({ ...draft, skill: event.target.value })} /></label>
            <button type="submit" className="button button-primary"><Filter size={13} /> Apply</button>
            <label className="form-field"><span className="form-label">Minimum salary</span><input className="input" type="number" min={0} placeholder="Any" value={draft.minimum_salary} onChange={(event) => setDraft({ ...draft, minimum_salary: event.target.value })} /></label>
            <label className="form-field"><span className="form-label">Maximum salary</span><input className="input" type="number" min={0} placeholder="Any" value={draft.maximum_salary} onChange={(event) => setDraft({ ...draft, maximum_salary: event.target.value })} /></label>
            <label className="form-field"><span className="form-label">Sort by</span><select className="select" value={draft.sort} onChange={(event) => setDraft({ ...draft, sort: event.target.value as JobFilters['sort'] })}><option value="newest">Newest</option><option value="salary_high">Salary: high to low</option><option value="salary_low">Salary: low to high</option><option value="title">Title</option></select></label>
            <span />
          </form>
          {!result ? <div className="skeleton" style={{ height: 150 }} /> : result.jobs.length ? (
            <>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Job posting</th><th>Location</th><th>Salary</th><th>Type</th><th>Source</th></tr></thead>
                  <tbody>
                    {result.jobs.map((job) => (
                      <tr key={job.posting_id}>
                        <td><a className="job-title-link" href={job.posting_url} target="_blank" rel="noreferrer">{job.title} <ArrowUpRight size={10} /></a><div className="table-secondary">{job.employer ?? 'Employer not listed'} · {job.created_at ? formatDate(job.created_at) : 'Date unknown'}</div>{job.skills.length > 0 && <div className="job-tags">{job.skills.slice(0, 5).map((skill) => <span className="tag" key={skill}>{skill}</span>)}</div>}</td>
                        <td>{job.location ?? 'Not listed'}</td>
                        <td>{formatSalary(job.salary_min, job.salary_max, job.salary_currency, job.salary_period)}</td>
                        <td>{job.job_type ?? '—'}</td>
                        <td><span className="badge">{job.source}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="pagination">
                <span>Page {result.page} of {Math.max(1, Math.ceil(result.total / result.page_size))} · {result.total} results</span>
                <div style={{ display: 'flex', gap: 6 }}>
                  <button type="button" className="icon-button" aria-label="Previous page" disabled={result.page <= 1} onClick={() => setFilters({ ...filters, page: filters.page - 1 })}><ChevronLeft size={14} /></button>
                  <button type="button" className="icon-button" aria-label="Next page" disabled={result.page * result.page_size >= result.total} onClick={() => setFilters({ ...filters, page: filters.page + 1 })}><ChevronRight size={14} /></button>
                </div>
              </div>
            </>
          ) : <EmptyState icon={<Search size={18} />} title={result ? 'No matching postings' : 'Loading postings'} detail={result ? 'Try broadening or clearing your filters.' : 'The API is loading saved job data.'} />}
        </Card>
      )}
    </>
  )
}

function MarketInsightsPage() {
  const { executionId, available, setActiveExecutionId } = useSelectedExecution()
  const [insightsRecord, setInsightsRecord] = useState<{
    executionId: string
    data: InsightsResponse
  } | null>(null)
  const [error, setError] = useState('')
  const data = insightsRecord?.executionId === executionId
    ? insightsRecord.data
    : null

  useEffect(() => {
    let cancelled = false
    if (!executionId) return
    getInsights(executionId)
      .then((result) => { if (!cancelled) { setInsightsRecord({ executionId, data: result }); setError('') } })
      .catch((reason: Error) => { if (!cancelled) setError(reason.message) })
    return () => { cancelled = true }
  }, [executionId])

  const statistics = data?.market_statistics
  const demand = objectValue(statistics?.demand)
  const compensation = objectValue(statistics?.compensation)
  const skills = objectValue(statistics?.skills)
  const salaryObservationCount = arrayValue(compensation.observations).length
  const skillCounts = arrayValue(skills.skills).map((item) => ({
    skill: String(objectValue(item).skill ?? 'Unknown'),
    postings: Number(objectValue(item).posting_count ?? 0),
    percentage: Number(objectValue(item).percentage ?? 0),
  }))
  const recencyRows = [
    { period: 'Last 7 days', postings: Number(demand.last_7_days ?? 0) },
    { period: '8–30 days', postings: Number(demand.days_8_to_30 ?? 0) },
    { period: '31–90 days', postings: Number(demand.days_31_to_90 ?? 0) },
    { period: 'Older', postings: Number(demand.older_than_90_days ?? 0) },
  ]

  return (
    <>
      <PageHeading eyebrow="Market analysis" title="Market intelligence" description="Explore demand, compensation, and skills computed from the selected posting sample." actions={available.length ? (
        <label className="form-field" style={{ minWidth: 220 }}><span className="form-label">Execution</span><select className="select" value={executionId} onChange={(event) => setActiveExecutionId(event.target.value)}>{available.map((item) => <option value={item.execution_id} key={item.execution_id}>{item.role} · {item.location} · {formatDate(item.created_at)}</option>)}</select></label>
      ) : undefined} />
      {error && <div className="error-banner" role="alert"><AlertCircle size={15} /> {error}</div>}
      {!executionId ? <Card title="No market analysis yet"><EmptyState icon={<BarChart3 size={18} />} title="Select a completed discovery" detail="Market insights are calculated from collected and analyzed job postings." action={<Link className="button button-primary" to="/search">Run discovery</Link>} /></Card> : !data ? <Card title="Loading market analysis"><div className="skeleton" style={{ height: 220 }} /></Card> : statistics ? (
        <>
          <div className="insight-cards" style={{ marginBottom: 15 }}>
            <div className="card insight-card"><div className="insight-label">Relevant postings analyzed</div><div className="insight-value">{String(demand.total_relevant_postings ?? '—')}</div><div className="insight-note">Observed records in this run</div></div>
            <div className="card insight-card"><div className="insight-label">Annual median salary</div><div className="insight-value">{formatMoney(compensation.p50, String(compensation.target_currency ?? ''))}</div><div className="insight-note">{String(compensation.disclosure_percentage ?? '—')}% salary disclosure rate · annualized</div></div>
            <div className="card insight-card"><div className="insight-label">Hiring outlook</div><div className="insight-value">{String(statistics.hiring_outlook ?? '—')}</div><div className="insight-note">{String(statistics.hiring_outlook_reason ?? 'Calculated from the observed sample.')}</div></div>
          </div>
          <div className="dashboard-grid">
            <Card title="Posting recency" subtitle="Observed posting dates grouped by age">
              <div className="chart-wrap">
                <Suspense fallback={<div className="chart-empty">Loading chart…</div>}>
                  <PostingRecencyChart data={recencyRows} />
                </Suspense>
              </div>
            </Card>
            <Card title="Salary distribution" subtitle={`Annualized observations${compensation.target_currency ? ` · ${String(compensation.target_currency)}` : ''}`}>
              <div className="insight-cards">
                {[
                  { label: '25th percentile', value: compensation.p25 },
                  { label: 'Median', value: compensation.p50 },
                  { label: '75th percentile', value: compensation.p75 },
                ].map(({ label, value }) => <div className="insight-card" key={label}><div className="insight-label">{label}</div><div className="insight-value" style={{ fontSize: 14 }}>{formatMoney(value, String(compensation.target_currency ?? ''))}</div></div>)}
              </div>
              <div className="card-subtitle" style={{ marginTop: 15 }}>{salaryObservationCount} eligible salary observations. Missing or unsupported salary values are excluded.</div>
            </Card>
          </div>
          <Card title="Skills in demand" subtitle="Evidence-backed skills and the number of postings that mention each" >
            {skillCounts.length ? <div className="table-wrap"><table><thead><tr><th>Skill</th><th>Postings</th><th>Share</th></tr></thead><tbody>{skillCounts.slice(0, 15).map((item) => <tr key={item.skill}><td className="table-primary">{item.skill}</td><td>{item.postings}</td><td>{item.percentage.toFixed(1)}%</td></tr>)}</tbody></table></div> : <EmptyState icon={<Sparkles size={18} />} title="No skill evidence available" detail="This execution has no successful skill analysis records." />}
          </Card>
        </>
      ) : <Card title="No market statistics"><EmptyState icon={<BarChart3 size={18} />} title="Analysis is not available" detail="The selected execution may still be running or may have stopped before analysis." action={<Link className="button" to="/monitor">Check execution</Link>} /></Card>}
    </>
  )
}

function ReportRow({ report, compact = false }: { report: ReportSummary; compact?: boolean }) {
  const icon = report.format === 'json' ? <FileJson size={17} /> : <FileText size={17} />
  const downloadUrl = report.format === 'json'
    ? reportDownloadUrl(report.report_id)
    : reportPdfDownloadUrl(report.report_id)
  const downloadLabel = report.format === 'json' ? 'Download JSON report' : 'Download PDF report'
  const displayFormat = report.format === 'json' ? 'JSON' : 'PDF'
  return (
    <div className="report-item">
      <div className="report-left">
        <span className="report-file">{icon}</span>
        <div style={{ minWidth: 0 }}><div className="report-name">{report.role} · {report.location} <span className="badge">{displayFormat}</span></div><div className="report-meta">{report.analyzed_postings} postings · {formatDate(report.generated_at)}</div></div>
      </div>
      {!compact && <div className="report-actions"><Link className="icon-button" to={`/reports?report=${encodeURIComponent(report.report_id)}`} aria-label="Preview report"><ArrowUpRight size={14} /></Link><a className="button" href={downloadUrl} aria-label={downloadLabel}><Download size={13} /> Download {displayFormat}</a></div>}
      {compact && <Link className="icon-button" to={`/reports?report=${encodeURIComponent(report.report_id)}`} aria-label="Open report"><ArrowUpRight size={14} /></Link>}
    </div>
  )
}

function ReportsPage() {
  const [reports, setReports] = useState<ReportSummary[]>([])
  const [selectedRecord, setSelectedRecord] = useState<{
    reportId: string
    report: ReportContent
  } | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [params, setParams] = useSearchParams()
  const selectedId = params.get('report')
  const selected = selectedRecord?.reportId === selectedId
    ? selectedRecord.report
    : null

  useEffect(() => {
    let cancelled = false
    getReports()
      .then((value) => { if (!cancelled) { setReports(value); setError('') } })
      .catch((reason: Error) => { if (!cancelled) setError(reason.message) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    let cancelled = false
    if (!selectedId) return
    getReport(selectedId)
      .then((value) => { if (!cancelled) { setSelectedRecord({ reportId: selectedId, report: value }); setError('') } })
      .catch((reason: Error) => { if (!cancelled) setError(reason.message) })
    return () => { cancelled = true }
  }, [selectedId])

  function closePreview() {
    const next = new URLSearchParams(params)
    next.delete('report')
    setParams(next)
  }

  return (
    <>
      <PageHeading eyebrow="Exports" title="Reports" description="Download market briefs as PDFs or save structured JSON data from real executions." />
      {error && <div className="error-banner" role="alert"><AlertCircle size={15} /> {error}</div>}
      <div className={selected ? 'dashboard-grid' : ''}>
        <Card title="Generated reports" subtitle={`${reports.length} saved report${reports.length === 1 ? '' : 's'}`}>
          {loading ? <div className="skeleton" style={{ height: 120 }} /> : reports.length ? <div className="report-list">{reports.map((report) => <ReportRow key={report.report_id} report={report} />)}</div> : <EmptyState icon={<FileText size={18} />} title="No reports available" detail="Reports are created after an execution completes report generation." action={<Link className="button button-primary" to="/search">Start discovery</Link>} />}
        </Card>
        {selected && (
          <Card title="Report preview" subtitle={`${selected.format.toUpperCase()} · ${selected.role} in ${selected.location}`} action={<button className="icon-button" type="button" onClick={closePreview} aria-label="Close preview"><X size={14} /></button>}>
            <div className="report-content">{selected.content}</div>
            <div className="form-actions">
              <a className="button button-primary" href={reportPdfDownloadUrl(selected.report_id)}><Download size={14} /> Download PDF</a>
              {selected.format === 'json' && <a className="button" href={reportDownloadUrl(selected.report_id)}><Download size={14} /> Download JSON</a>}
            </div>
          </Card>
        )}
      </div>
    </>
  )
}

function SettingsPage() {
  const [settings, setSettings] = useState<SettingsResponse | null>(null)
  const [health, setHealth] = useState<'ok' | 'error' | 'loading'>('loading')
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    Promise.all([getSettings(), getHealth()])
      .then(([config]) => { if (!cancelled) { setSettings(config); setHealth('ok'); setError('') } })
      .catch((reason: Error) => { if (!cancelled) { setHealth('error'); setError(reason.message) } })
    return () => { cancelled = true }
  }, [])

  return (
    <>
      <PageHeading eyebrow="System" title="Settings & connectivity" description="Check backend health and see whether the required live providers are configured." />
      {error && <div className="error-banner" role="alert"><AlertCircle size={15} /> {error}</div>}
      <div className="dashboard-grid">
        <Card title="Service health" subtitle="Live status returned by the backend API">
          <div className="settings-list">
            <SettingRow label="HTTP API" description="FastAPI service availability" value={health === 'ok' ? <span className="badge badge-success"><CheckCircle2 size={11} /> Operational</span> : health === 'loading' ? 'Checking…' : <span className="badge badge-error">Unavailable</span>} />
            <SettingRow label="Persistent storage" description="SQLite execution and report data" value={health === 'ok' ? 'Connected' : 'Unknown'} />
            <SettingRow label="Application version" description="Installed backend package" value={settings?.version ?? '—'} />
            <SettingRow label="Default country" description="Adzuna country code" value={settings?.default_country ?? '—'} />
          </div>
        </Card>
        <Card title="Provider configuration" subtitle="Credentials are never shown by this API">
          <div className="settings-list">
            <SettingRow label="Adzuna API" description="Required to retrieve live job postings" value={<ConfigurationBadge configured={settings?.adzuna_configured} />} />
            <SettingRow label="Gemini API key" description="Required for live LLM-assisted analysis" value={<ConfigurationBadge configured={settings?.llm_configured} />} />
            <SettingRow label="Live LLM access" description="Backend live-mode feature flag" value={<ConfigurationBadge configured={settings?.live_llm_enabled} />} />
            <SettingRow label="Configured model" description="Model identifier; no key material is returned" value={settings?.llm_model ?? '—'} />
            <SettingRow label="Checkpointing" description="LangGraph checkpoint storage lifetime" value={settings?.checkpointing ?? '—'} />
          </div>
          <div className="error-banner" style={{ marginTop: 13, marginBottom: 0 }}><ShieldCheck size={15} /> Set or rotate provider credentials in the backend environment, never in the browser.</div>
        </Card>
      </div>
    </>
  )
}

function SettingRow({ label, description, value }: { label: string; description: string; value: ReactNode }) {
  return <div className="setting-row"><div><div className="setting-name">{label}</div><div className="setting-description">{description}</div></div><div className="setting-value">{value}</div></div>
}

function ConfigurationBadge({ configured }: { configured: boolean | undefined }) {
  if (configured === undefined) return <span className="badge">Unknown</span>
  return configured ? <span className="badge badge-success">Configured</span> : <span className="badge badge-warning">Not configured</span>
}

function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Unknown date'
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function formatMoney(value: unknown, currency: string): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'Not available'
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency: currency || 'USD',
      maximumFractionDigits: 0,
    }).format(value)
  } catch {
    return `${currency} ${Math.round(value).toLocaleString()}`
  }
}

function formatSalary(
  minimum: number | null,
  maximum: number | null,
  currency: string | null,
  period: string | null,
): string {
  if (minimum === null && maximum === null) return 'Not disclosed'
  const range = minimum !== null && maximum !== null
    ? `${formatMoney(minimum, currency ?? '')} – ${formatMoney(maximum, currency ?? '')}`
    : formatMoney(minimum ?? maximum, currency ?? '')
  return `${range}${period ? ` / ${period}` : ''}`
}

function objectValue(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {}
}

function arrayValue(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<OverviewPage />} />
          <Route path="search" element={<SearchPage />} />
          <Route path="monitor" element={<ExecutionMonitorPage />} />
          <Route path="explorer" element={<JobExplorerPage />} />
          <Route path="insights" element={<MarketInsightsPage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}

function NotFoundPage() {
  return (
    <div className="connection-screen">
      <div className="card connection-card">
        <div className="empty-icon"><AlertCircle size={20} /></div>
        <h1>Page not found</h1>
        <p>This route is not part of the Talent Market Scout workspace.</p>
        <Link className="button button-primary" to="/">Return to overview</Link>
      </div>
    </div>
  )
}

export default App
