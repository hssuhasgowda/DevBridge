import { CheckCircle2, CircleSlash, FileText, Loader2, RefreshCw } from 'lucide-react'
import type { UploadDecision } from '../../types/api'
import type { UploadRecord } from '../../types/session'
import { formatBytes, formatDateTime } from '../../utils/format'
import { Badge, type BadgeTone } from '../common/Badge'

const DECISIONS: Record<UploadDecision, { label: string; tone: BadgeTone; note: string }> = {
  new_document: { label: 'New document', tone: 'success', note: 'Indexed as a new document.' },
  new_version: { label: 'New version', tone: 'brand', note: 'Content changed, so a new version was created. Unchanged chunks reused their vectors.' },
  unchanged_file: { label: 'Unchanged file', tone: 'neutral', note: 'The same file was uploaded before. Nothing needed processing.' },
  unchanged_content: { label: 'Unchanged content', tone: 'neutral', note: 'The extracted text matches an existing version. No new version was created.' },
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2 text-center">
      <p className="text-lg font-semibold text-slate-900 tabular-nums">{value}</p>
      <p className="text-[11px] tracking-wide text-slate-500 uppercase">{label}</p>
    </div>
  )
}

interface UploadResultCardProps {
  record: UploadRecord
  reconciling: boolean
  onReconcile: (record: UploadRecord) => void
}

export function UploadResultCard({ record, reconciling, onReconcile }: UploadResultCardProps) {
  const { result } = record
  const decision = result.decision ? DECISIONS[result.decision] : null
  const unchanged = result.status === 'unchanged'

  return (
    <article className="card p-5">
      <div className="flex items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-600"><FileText className="size-5" aria-hidden /></span>
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-semibold">{record.fileName}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{formatBytes(record.fileSize)} · {formatDateTime(record.uploadedAt)}</p>
        </div>
        <Badge tone={unchanged ? 'neutral' : 'success'}>
          {unchanged ? <CircleSlash className="size-3" aria-hidden /> : <CheckCircle2 className="size-3" aria-hidden />}
          {unchanged ? 'Unchanged' : 'Completed'}
        </Badge>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
        <Badge>Document #{result.document_id}</Badge>
        {result.version_number !== null && <Badge tone="brand">Version {result.version_number}</Badge>}
        {decision && <Badge tone={decision.tone}>{decision.label}</Badge>}
      </div>
      {decision && <p className="mt-2 text-xs text-slate-500">{decision.note}</p>}

      <div className="mt-4 grid grid-cols-4 gap-2">
        <Stat label="Chunks" value={result.chunk_count} />
        <Stat label="Embedded" value={result.embedded} />
        <Stat label="Reused" value={result.reused} />
        <Stat label="Deleted" value={result.deleted} />
      </div>

      <div className="mt-4 flex items-center justify-between gap-3 border-t border-line pt-3">
        <p className="text-xs text-slate-500">Reconcile re-checks that the database and vector index agree.</p>
        <button type="button" className="btn-secondary btn-sm shrink-0" onClick={() => onReconcile(record)} disabled={reconciling}>
          {reconciling ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />} Reconcile
        </button>
      </div>
    </article>
  )
}
