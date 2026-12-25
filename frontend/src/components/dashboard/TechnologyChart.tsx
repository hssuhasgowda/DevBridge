import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

export interface TechnologyCount {
  technology: string
  count: number
}

export function TechnologyChart({ data }: { data: TechnologyCount[] }) {
  const height = Math.max(160, data.length * 40 + 24)
  return (
    <div style={{ height }} role="img" aria-label={`Bar chart of knowledge records per technology: ${data.map((d) => `${d.technology} ${d.count}`).join(', ')}`}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 0 }}>
          <CartesianGrid horizontal={false} stroke="#eceff6" />
          <XAxis type="number" allowDecimals={false} tick={{ fontSize: 12, fill: '#64748b' }} axisLine={false} tickLine={false} />
          <YAxis type="category" dataKey="technology" width={96} tick={{ fontSize: 12, fill: '#334155' }} axisLine={false} tickLine={false} />
          <Tooltip
            cursor={{ fill: '#f0f0ff' }}
            formatter={(value) => [`${value}`, 'Records']}
            contentStyle={{ borderRadius: 10, border: '1px solid #e4e7f0', fontSize: 12 }}
          />
          <Bar dataKey="count" fill="#6d5ceb" radius={[0, 6, 6, 0]} barSize={18} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
