import type {
  DashboardSummary,
  ExecutionStatus,
  HealthResponse,
  InsightsResponse,
  JobFilters,
  JobPage,
  ReportContent,
  ReportSummary,
  SearchAccepted,
  SettingsResponse,
} from './types'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...init?.headers,
      },
    })
  } catch {
    throw new Error('Cannot reach the Talent Market Scout API. Check that the backend is running.')
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status}).`
    try {
      const body = (await response.json()) as { detail?: string; error?: string }
      detail = body.detail ?? body.error ?? detail
    } catch {
      // Keep the HTTP status message when the server does not return JSON.
    }
    throw new Error(detail)
  }

  return (await response.json()) as T
}

export function getHealth(): Promise<HealthResponse> {
  return request('/api/health')
}

export function getDashboardSummary(): Promise<DashboardSummary> {
  return request('/api/dashboard/summary')
}

export function getSettings(): Promise<SettingsResponse> {
  return request('/api/settings')
}

export function startSearch(input: {
  role: string
  location: string
  max_results: number
}): Promise<SearchAccepted> {
  return request('/api/search', { method: 'POST', body: JSON.stringify(input) })
}

export function getExecution(executionId: string): Promise<ExecutionStatus> {
  return request(`/api/search/${encodeURIComponent(executionId)}`)
}

export function resumeExecution(
  executionId: string,
  answers: Record<string, string>,
): Promise<SearchAccepted> {
  return request(`/api/search/${encodeURIComponent(executionId)}/resume`, {
    method: 'POST',
    body: JSON.stringify({ answers }),
  })
}

export function getJobs(
  executionId: string,
  filters: JobFilters,
): Promise<JobPage> {
  const params = new URLSearchParams()
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== '' && value !== undefined) params.set(key, String(value))
  })
  return request(
    `/api/search/${encodeURIComponent(executionId)}/jobs?${params.toString()}`,
  )
}

export function getInsights(executionId: string): Promise<InsightsResponse> {
  return request(`/api/search/${encodeURIComponent(executionId)}/insights`)
}

export function getReports(): Promise<ReportSummary[]> {
  return request('/api/reports')
}

export function getReport(reportId: string): Promise<ReportContent> {
  return request(`/api/reports/${encodeURIComponent(reportId)}`)
}

export function reportDownloadUrl(reportId: string): string {
  return `${API_BASE_URL}/api/reports/${encodeURIComponent(reportId)}/download`
}

export function reportPdfDownloadUrl(reportId: string): string {
  return `${API_BASE_URL}/api/reports/${encodeURIComponent(reportId)}/pdf`
}
