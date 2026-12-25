import type { LucideIcon } from 'lucide-react'
import { Skeleton } from '../common/Skeleton'

interface StatCardProps {
  icon: LucideIcon
  label: string
  value: number | null
  loading?: boolean
  caption: string
  unavailable?: boolean
}

export function StatCard({ icon: Icon, label, value, loading, caption, unavailable }: StatCardProps) {
  return (
    <div className="card p-5">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-slate-500">{label}</p>
        <span className="flex size-9 items-center justify-center rounded-lg bg-brand-50 text-brand-600"><Icon className="size-[18px]" aria-hidden /></span>
      </div>
      <div className="mt-3 h-9">
        {loading ? <Skeleton className="h-8 w-16" /> : unavailable || value === null ? (
          <p className="text-2xl font-semibold text-slate-300" title="Unavailable">—</p>
        ) : (
          <p className="text-3xl font-semibold tracking-tight text-slate-900 tabular-nums">{value}</p>
        )}
      </div>
      <p className="mt-1 text-xs text-slate-500">{unavailable ? 'Unavailable: backend not reachable' : caption}</p>
    </div>
  )
}
