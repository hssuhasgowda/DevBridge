import { AlertCircle, FileText, Loader2, RotateCcw, X } from 'lucide-react'
import { formatBytes } from '../../utils/format'

export interface QueueItem {
  key: string
  file: File
  status: 'queued' | 'uploading' | 'processing' | 'error'
  progress: number
  error?: string
  code?: string | null
}

export function UploadQueue({ items, onRemove, onRetry }: { items: QueueItem[]; onRemove: (key: string) => void; onRetry: (key: string) => void }) {
  if (items.length === 0) return null
  return (
    <ul className="space-y-2" aria-label="Upload queue">
      {items.map((item) => (
        <li key={item.key} className="card flex items-start gap-3 p-3.5">
          <span className={`mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg ${item.status === 'error' ? 'bg-red-50 text-red-600' : 'bg-brand-50 text-brand-600'}`}>
            {item.status === 'error' ? <AlertCircle className="size-[18px]" /> : <FileText className="size-[18px]" />}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <p className="truncate text-sm font-medium text-slate-900">{item.file.name}</p>
              <span className="shrink-0 text-xs text-slate-400">{formatBytes(item.file.size)}</span>
            </div>

            {item.status === 'queued' && <p className="mt-0.5 text-xs text-slate-500">Waiting…</p>}
            {item.status === 'uploading' && (
              <>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={item.progress} aria-valuemin={0} aria-valuemax={100} aria-label={`Uploading ${item.file.name}`}>
                  <div className="h-full rounded-full bg-brand-500 transition-all" style={{ width: `${item.progress}%` }} />
                </div>
                <p className="mt-1 text-xs text-slate-500">Uploading… {item.progress}%</p>
              </>
            )}
            {item.status === 'processing' && (
              <>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label={`Processing ${item.file.name}`}>
                  <div className="h-full w-1/3 animate-pulse rounded-full bg-brand-400" />
                </div>
                <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-500">
                  <Loader2 className="size-3 animate-spin" aria-hidden /> Extracting text, chunking and embedding. This can take a minute for large files.
                </p>
              </>
            )}
            {item.status === 'error' && (
              <p className="mt-1 text-sm text-red-700" role="alert">
                {item.error}
                {item.code && <span className="ml-1.5 font-mono text-xs text-red-400">({item.code})</span>}
              </p>
            )}
          </div>
          {item.status === 'error' && (
            <button type="button" onClick={() => onRetry(item.key)} className="btn-icon btn-ghost p-1.5" aria-label={`Retry ${item.file.name}`} title="Retry">
              <RotateCcw className="size-4" />
            </button>
          )}
          {(item.status === 'error' || item.status === 'queued') && (
            <button type="button" onClick={() => onRemove(item.key)} className="btn-icon btn-ghost p-1.5" aria-label={`Remove ${item.file.name}`} title="Remove">
              <X className="size-4" />
            </button>
          )}
        </li>
      ))}
    </ul>
  )
}
