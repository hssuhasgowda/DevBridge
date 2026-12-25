import { AlertTriangle, Info } from 'lucide-react'
import type { ReactNode } from 'react'

export function Notice({ tone = 'info', title, children }: { tone?: 'info' | 'warning'; title: string; children?: ReactNode }) {
  const warn = tone === 'warning'
  const Icon = warn ? AlertTriangle : Info
  return (
    <div className={`flex gap-3 rounded-xl border p-4 ${warn ? 'border-amber-200 bg-amber-50/70' : 'border-brand-100 bg-brand-50/60'}`}>
      <Icon className={`mt-0.5 size-5 shrink-0 ${warn ? 'text-amber-600' : 'text-brand-600'}`} aria-hidden />
      <div className="min-w-0 text-sm">
        <p className="font-semibold text-slate-900">{title}</p>
        {children && <div className="mt-0.5 text-slate-600">{children}</div>}
      </div>
    </div>
  )
}
