import { AlertCircle, BookOpenCheck, RotateCcw, ShieldAlert, Sparkles, UserRound } from 'lucide-react'
import { useRef, useState } from 'react'
import type { ChatMessage as Message } from '../../types/session'
import { formatPages, formatTime } from '../../utils/format'
import { describeDegraded, describeReason } from '../../utils/labels'
import { Badge } from '../common/Badge'
import { AnswerText } from './AnswerText'
import { RetrievalDetails } from './RetrievalDetails'
import { SourceCard } from './SourceCard'

export function UserBubble({ message }: { message: Message }) {
  return (
    <div className="flex animate-rise justify-end gap-3">
      <div className="max-w-[85%] sm:max-w-[75%]">
        <div className="rounded-2xl rounded-tr-md bg-brand-600 px-4 py-3 text-[15px] leading-relaxed whitespace-pre-wrap text-white shadow-sm">{message.content}</div>
        <p className="mt-1 text-right text-[11px] text-slate-400">{formatTime(message.createdAt)}</p>
      </div>
      <span className="mt-0.5 hidden size-8 shrink-0 items-center justify-center rounded-full bg-slate-200 text-slate-600 sm:flex"><UserRound className="size-4" aria-hidden /></span>
    </div>
  )
}

export function ErrorBubble({ message, onRetry, busy }: { message: Message; onRetry: (question: string) => void; busy: boolean }) {
  return (
    <div className="flex animate-rise gap-3" role="alert">
      <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-red-100 text-red-600"><AlertCircle className="size-4" aria-hidden /></span>
      <div className="max-w-[85%] rounded-2xl rounded-tl-md border border-red-200 bg-red-50 px-4 py-3 sm:max-w-[75%]">
        <p className="text-sm text-red-800">{message.content}</p>
        {message.retryQuestion && (
          <button type="button" className="btn-secondary btn-sm mt-3" onClick={() => onRetry(message.retryQuestion!)} disabled={busy}>
            <RotateCcw className="size-3.5" /> Retry
          </button>
        )}
      </div>
    </div>
  )
}

export function AssistantBubble({ message }: { message: Message }) {
  const response = message.response
  const insufficient = response ? response.status === 'insufficient_evidence' : message.restoredStatus === 'insufficient_evidence'
  const [active, setActive] = useState<string | null>(null)
  const [sourcesOpen, setSourcesOpen] = useState(false)
  const refs = useRef<Record<string, HTMLDivElement | null>>({})

  const citations = response?.citations ?? []
  const related = response?.related_sources ?? []
  const restored = message.restoredCitations ?? []
  const sourceIds = [...citations, ...related].map((c) => c.source_id)

  const cite = (id: string) => {
    setSourcesOpen(true)
    setActive(id)
    window.setTimeout(() => refs.current[id]?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 60)
    window.setTimeout(() => setActive((current) => (current === id ? null : current)), 2800)
  }

  const reason = describeReason(response?.reason ?? null)
  const sourceCount = citations.length + related.length

  return (
    <div className="flex animate-rise gap-3">
      <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-brand-500 to-brand-700 text-white shadow-sm"><Sparkles className="size-4" aria-hidden /></span>
      <div className="min-w-0 max-w-[92%] flex-1 sm:max-w-[80%]">
        <div className={`rounded-2xl rounded-tl-md border bg-white px-4 py-3.5 shadow-card ${insufficient ? 'border-amber-300' : 'border-line'}`}>
          <div className="mb-2.5 flex flex-wrap items-center gap-2">
            {insufficient ? (
              <Badge tone="warning"><ShieldAlert className="size-3" aria-hidden />Insufficient evidence</Badge>
            ) : (
              <Badge tone="success"><BookOpenCheck className="size-3" aria-hidden />Grounded in {citations.length || restored.length} {(citations.length || restored.length) === 1 ? 'source' : 'sources'}</Badge>
            )}
          </div>

          {insufficient && (
            <p className="mb-3 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
              {reason ?? 'The retrieved documents do not contain enough evidence to answer reliably.'} No claim below is backed by a citation.
            </p>
          )}

          <AnswerText text={message.content} sourceIds={sourceIds} onCite={cite} />

          {response && response.degraded.length > 0 && (
            <ul className="mt-3 space-y-1 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
              {response.degraded.map((d) => <li key={d}>⚠ {describeDegraded(d)}</li>)}
            </ul>
          )}
        </div>

        {response && sourceCount > 0 && (
          <div className="mt-3">
            <button type="button" onClick={() => setSourcesOpen((o) => !o)} aria-expanded={sourcesOpen} className="text-xs font-medium text-brand-700 hover:underline">
              {sourcesOpen ? 'Hide' : 'Show'} {insufficient ? `${related.length} related ${related.length === 1 ? 'source' : 'sources'} (not cited)` : `${citations.length} cited ${citations.length === 1 ? 'source' : 'sources'}${related.length ? ` and ${related.length} related` : ''}`}
            </button>
            {sourcesOpen && (
              <div className="mt-2 animate-fade-in space-y-2">
                {citations.length > 0 && <p className="text-[11px] font-semibold tracking-wider text-slate-500 uppercase">Cited</p>}
                {citations.map((c) => <SourceCard key={c.chunk_id} citation={c} highlighted={active === c.source_id} ref={(el) => { refs.current[c.source_id] = el }} />)}
                {related.length > 0 && <p className="pt-1 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">Related, retrieved but not cited</p>}
                {related.map((c) => <SourceCard key={c.chunk_id} citation={c} related highlighted={active === c.source_id} ref={(el) => { refs.current[c.source_id] = el }} />)}
              </div>
            )}
          </div>
        )}

        {!response && restored.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {restored.map((c) => (
              <Badge key={c.source_id} tone="brand" className="max-w-full">
                <span className="font-semibold">{c.source_id}</span>
                <span className="truncate">{c.document_name} · {formatPages(c.page_start, c.page_end)}</span>
              </Badge>
            ))}
          </div>
        )}

        {response && <RetrievalDetails response={response} />}
        <p className="mt-1.5 text-[11px] text-slate-400">{formatTime(message.createdAt)}</p>
      </div>
    </div>
  )
}

export function ThinkingBubble() {
  return (
    <div className="flex gap-3" role="status" aria-label="The assistant is searching documents and writing an answer">
      <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-brand-500 to-brand-700 text-white"><Sparkles className="size-4" aria-hidden /></span>
      <div className="rounded-2xl rounded-tl-md border border-line bg-white px-4 py-3.5 shadow-card">
        <div className="flex items-center gap-3">
          <span className="flex gap-1" aria-hidden>
            {[0, 1, 2].map((i) => <span key={i} className="size-2 animate-bounce rounded-full bg-brand-400" style={{ animationDelay: `${i * 140}ms` }} />)}
          </span>
          <span className="text-sm text-slate-500">Searching documents and drafting an answer…</span>
        </div>
      </div>
    </div>
  )
}
