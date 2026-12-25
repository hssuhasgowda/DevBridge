import { ChevronDown, FileText } from 'lucide-react'
import { forwardRef, useState } from 'react'
import type { Citation } from '../../types/api'
import { formatPages, formatScore } from '../../utils/format'
import { sourceLabel } from '../../utils/labels'
import { Badge } from '../common/Badge'

interface SourceCardProps {
  citation: Citation
  highlighted?: boolean
  related?: boolean
}

export const SourceCard = forwardRef<HTMLDivElement, SourceCardProps>(function SourceCard({ citation, highlighted, related }, ref) {
  const [open, setOpen] = useState(false)
  const expanded = open || highlighted
  return (
    <div
      ref={ref}
      className={`rounded-xl border bg-white p-3.5 transition-all ${highlighted ? 'border-brand-400 ring-4 ring-brand-100' : 'border-line'}`}
    >
      <div className="flex items-start gap-2.5">
        <span className={`flex h-6 min-w-6 shrink-0 items-center justify-center rounded-md px-1 text-xs font-semibold ${related ? 'bg-slate-100 text-slate-600' : 'bg-brand-100 text-brand-800'}`}>
          {citation.source_id}
        </span>
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-1.5 text-sm font-medium text-slate-900">
            <FileText className="size-3.5 shrink-0 text-slate-400" aria-hidden />
            <span className="truncate">{citation.document_name}</span>
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            {formatPages(citation.page_start, citation.page_end)} · v{citation.document_version} · document #{citation.document_id}
            {citation.heading && <> · {citation.heading}</>}
          </p>
        </div>
        <button type="button" onClick={() => setOpen((o) => !o)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-expanded={expanded} aria-label={expanded ? 'Hide excerpt' : 'Show excerpt'}>
          <ChevronDown className={`size-4 transition-transform ${expanded ? 'rotate-180' : ''}`} />
        </button>
      </div>
      {expanded && (
        <div className="mt-3 animate-fade-in">
          <blockquote className="border-l-2 border-brand-200 pl-3 text-sm leading-relaxed whitespace-pre-wrap text-slate-600">{citation.excerpt}</blockquote>
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            {citation.retrieval_sources.map((s) => <Badge key={s}>{sourceLabel(s)}</Badge>)}
            {citation.matched_identifiers.map((id) => <Badge key={id} tone="warning">{id}</Badge>)}
            <span className="ml-auto text-xs text-slate-400">rank #{citation.fusion_rank} · rerank {formatScore(citation.reranker_score, 1)}</span>
          </div>
        </div>
      )}
    </div>
  )
})
