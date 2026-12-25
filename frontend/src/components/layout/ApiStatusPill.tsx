import type { ApiStatus } from '../../hooks/useApiHealth'

const LABELS: Record<ApiStatus, { text: string; dot: string; tone: string }> = {
  checking: { text: 'Connecting', dot: 'bg-slate-400 animate-pulse', tone: 'text-slate-600' },
  online: { text: 'API connected', dot: 'bg-emerald-500', tone: 'text-emerald-700' },
  offline: { text: 'API offline', dot: 'bg-red-500', tone: 'text-red-700' },
}

export function ApiStatusPill({ status }: { status: ApiStatus }) {
  const { text, dot, tone } = LABELS[status]
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1.5 text-xs font-medium ${tone}`}
      role="status"
      title="Backend connection (GET /health)"
    >
      <span className={`size-2 rounded-full ${dot}`} aria-hidden />
      <span className="hidden sm:inline">{text}</span>
      <span className="sr-only sm:hidden">{text}</span>
    </span>
  )
}
