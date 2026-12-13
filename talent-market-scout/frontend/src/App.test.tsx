import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import {
  getDashboardSummary,
  getExecution,
  getReports,
  startSearch,
} from './api'
import type { DashboardSummary, ExecutionStatus } from './types'

vi.mock('./api', () => ({
  getDashboardSummary: vi.fn(),
  getExecution: vi.fn(),
  getHealth: vi.fn(),
  getInsights: vi.fn(),
  getJobs: vi.fn(),
  getReport: vi.fn(),
  getReports: vi.fn(),
  getSettings: vi.fn(),
  reportDownloadUrl: vi.fn((id: string) => `/api/reports/${id}/download`),
  reportPdfDownloadUrl: vi.fn((id: string) => `/api/reports/${id}/pdf`),
  resumeExecution: vi.fn(),
  startSearch: vi.fn(),
}))

const dashboard: DashboardSummary = {
  total_executions: 0,
  completed_executions: 0,
  total_unique_postings: 0,
  average_salary_by_currency: {},
  top_locations: [],
  role_distribution: [],
  top_skills: [],
  recent_activity: [],
  latest_reports: [],
}

const runningExecution: ExecutionStatus = {
  execution_id: 'test-execution',
  status: 'running',
  stage: 'Search initialization',
  role: 'Software Engineer',
  location: 'India',
  target_postings: 10,
  unique_postings: 0,
  duplicates_removed: 0,
  api_calls: 0,
  retry_count: 0,
  current_batch: 0,
  total_batches: 0,
  created_at: '2025-01-01T00:00:00Z',
  updated_at: '2025-01-01T00:00:01Z',
  errors: [],
  warnings: [],
  clarification_questions: [],
  events: [],
}

describe('Talent Market Scout web app', () => {
  afterEach(cleanup)

  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(getDashboardSummary).mockResolvedValue(dashboard)
  })

  it('validates required search fields before making an API request', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('link', { name: /Run discovery/i }))
    fireEvent.click(screen.getByRole('button', { name: /Start discovery/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Enter both a job role and a location',
    )
    expect(startSearch).not.toHaveBeenCalled()
  })

  it('starts a search and opens the live execution monitor', async () => {
    vi.mocked(startSearch).mockResolvedValue({
      execution_id: 'test-execution',
      status: 'queued',
      status_url: '/api/search/test-execution',
    })
    vi.mocked(getExecution).mockResolvedValue(runningExecution)
    render(<App />)

    fireEvent.click(await screen.findByRole('link', { name: /Run discovery/i }))
    fireEvent.change(screen.getByLabelText('Job role'), {
      target: { value: 'Software Engineer' },
    })
    fireEvent.change(screen.getByLabelText('Location'), {
      target: { value: 'India' },
    })
    fireEvent.change(screen.getByRole('spinbutton'), {
      target: { value: '10' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Start discovery/i }))

    await waitFor(() => {
      expect(startSearch).toHaveBeenCalledWith({
        role: 'Software Engineer',
        location: 'India',
        max_results: 10,
      })
    })
    expect(await screen.findByText('Current stage: Search initialization')).toBeInTheDocument()
    expect(screen.getByText('Unique postings')).toBeInTheDocument()
  })

  it('offers PDF downloads for Markdown market briefs', async () => {
    vi.mocked(getReports).mockResolvedValue([
      {
        report_id: 'markdown-report',
        execution_id: 'test-execution',
        format: 'markdown',
        role: 'Software Engineer',
        location: 'India',
        generated_at: '2025-01-01T00:00:00Z',
        analyzed_postings: 10,
      },
    ])
    render(<App />)

    fireEvent.click(await screen.findByRole('link', { name: /^Reports$/i }))

    const pdfLink = await screen.findByRole('link', { name: 'Download PDF report' })
    expect(pdfLink).toHaveAttribute('href', '/api/reports/markdown-report/pdf')
  })
})
