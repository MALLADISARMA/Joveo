export type ExecutionStatusValue =
  | 'queued'
  | 'running'
  | 'awaiting_input'
  | 'completed'
  | 'failed'

export interface ExecutionEvent {
  event_id: number
  stage: string
  status: string
  message: string
  created_at: string
}

export interface ClarificationQuestion {
  field: string
  question: string
}

export interface ExecutionStatus {
  execution_id: string
  status: ExecutionStatusValue
  stage: string
  role: string
  location: string
  target_postings: number
  unique_postings: number
  duplicates_removed: number
  api_calls: number
  retry_count: number
  current_batch: number
  total_batches: number
  created_at: string
  updated_at: string
  errors: string[]
  warnings: string[]
  clarification_questions: ClarificationQuestion[]
  events: ExecutionEvent[]
}

export interface JobRecord {
  posting_id: string
  title: string
  employer: string | null
  location: string | null
  description: string | null
  snippet: string | null
  salary_min: number | null
  salary_max: number | null
  salary_currency: string | null
  salary_period: string | null
  skills: string[]
  job_type: string | null
  category: string | null
  created_at: string | null
  source: string
  posting_url: string
}

export interface JobPage {
  execution_id: string
  page: number
  page_size: number
  total: number
  jobs: JobRecord[]
}

export interface ReportSummary {
  report_id: string
  execution_id: string
  format: 'json' | 'markdown'
  role: string
  location: string
  generated_at: string
  analyzed_postings: number
}

export interface ReportContent extends ReportSummary {
  content: string
}

export interface ActivitySummary {
  execution_id: string
  role: string
  location: string
  status: ExecutionStatusValue
  stage: string
  unique_postings: number
  created_at: string
}

export interface DashboardSummary {
  total_executions: number
  completed_executions: number
  total_unique_postings: number
  average_salary_by_currency: Record<string, number>
  top_locations: Array<{ location: string; postings: number }>
  role_distribution: Array<{ role: string; postings: number }>
  top_skills: Array<{ skill: string; postings: number }>
  recent_activity: ActivitySummary[]
  latest_reports: ReportSummary[]
}

export interface SettingsResponse {
  app_name: string
  version: string
  api_status: 'ok'
  adzuna_configured: boolean
  llm_configured: boolean
  live_llm_enabled: boolean
  llm_model: string | null
  default_country: string
  persistence: 'sqlite'
  checkpointing: 'in-memory'
}

export interface SearchAccepted {
  execution_id: string
  status: 'queued'
  status_url: string
}

export interface InsightsResponse {
  execution_id: string
  market_statistics: Record<string, unknown> | null
  brief: Record<string, unknown> | null
}

export interface HealthResponse {
  status: 'ok'
  database: 'ok'
}

export interface JobFilters {
  page: number
  page_size: number
  location: string
  company: string
  skill: string
  keyword: string
  minimum_salary: string
  maximum_salary: string
  sort: 'newest' | 'salary_high' | 'salary_low' | 'title'
}
