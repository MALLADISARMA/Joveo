import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

interface ChartItem {
  role: string
  postings: number
}

interface RecencyItem {
  period: string
  postings: number
}

export function RoleDistributionChart({ data }: { data: ChartItem[] }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -20 }}>
        <CartesianGrid stroke="#eef0f5" vertical={false} />
        <XAxis dataKey="role" tick={{ fill: '#8b95a8', fontSize: 9 }} axisLine={false} tickLine={false} interval={0} />
        <YAxis allowDecimals={false} tick={{ fill: '#9aa3b2', fontSize: 9 }} axisLine={false} tickLine={false} />
        <Tooltip cursor={{ fill: '#f5f6fb' }} />
        <Bar dataKey="postings" name="Postings" fill="#6277dd" radius={[5, 5, 0, 0]} maxBarSize={38} />
      </BarChart>
    </ResponsiveContainer>
  )
}

export function PostingRecencyChart({ data }: { data: RecencyItem[] }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 10, right: 10, bottom: 0, left: -20 }}>
        <CartesianGrid stroke="#eef0f5" vertical={false} />
        <XAxis dataKey="period" tick={{ fill: '#8b95a8', fontSize: 9 }} axisLine={false} tickLine={false} />
        <YAxis allowDecimals={false} tick={{ fill: '#9aa3b2', fontSize: 9 }} axisLine={false} tickLine={false} />
        <Tooltip />
        <Bar dataKey="postings" name="Postings" fill="#6277dd" radius={[5, 5, 0, 0]} maxBarSize={45} />
      </BarChart>
    </ResponsiveContainer>
  )
}
