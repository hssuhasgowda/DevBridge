import { ChevronDown, FileText, Hash } from 'lucide-react'
import { useState } from 'react'
import type { SearchHit } from '../../types/api'
import { formatPages, formatScore } from '../../utils/format'
import { sourceLabel } from '../../utils/labels'
import { Badge } from '../common/Badge'
import { Highlight } from '../common/Highlight'

const PREVIEW_CHARS = 420

export function SearchResultCard({ hit, query, position }: { hit: SearchHit; query: string; position: number }) {
  const [expanded, setExpanded] = useState(false)
  const [showScores, setShowScores] = useState(false)
  const long = hit.text.length > PREVIEW_CHARS
  const text = expanded || !long ? hit.text : `${hit.text.slice(0, PREVIEW_CHARS).trimEnd()}…`

  return (
    <article className="card card-hover p-5">
      <header className="flex items-start gap-3">
        <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-xs font-semibold text-slate-600 tabular-nums">{position}</span>
        <div className="min-w-0 flex-1">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold">
            <FileText className="size-4 shrink-0 text-brand-600" aria-hidden />
            <span className="truncate">{hit.document_name}</span>
          </h3>
          <p className="mt-0.5 text-xs text-slate-500">
            {formatPages(hit.page_start, hit.page_end)} · version {hit.document_version} · document #{hit.document_id}
          </p>
        </div>
        {hit.reranker_score !== null && (
          <Badge tone="brand" className="shrink-0" >Relevance {formatScore(hit.reranker_score, 1)}</Badge>
        )}
      </header>

      {hit.heading && <p className="mt-3 text-sm font-medium text-slate-800"><Highlight text={hit.heading} query={query} /></p>}
      <p className="mt-2 text-sm leading-relaxed whitespace-pre-wrap text-slate-600"><Highlight text={text} query={query} /></p>
      {long && (
        <button type="button" onClick={() => setExpanded((e) => !e)} className="mt-1.5 text-xs font-medium text-brand-700 hover:underline">
          {expanded ? 'Show less' : 'Show full passage'}
        </button>
      )}

      <footer className="mt-4 flex flex-wrap items-center gap-1.5 border-t border-line pt-3">
        {hit.retrieval_sources.map((s) => <Badge key={s}>{sourceLabel(s)}</Badge>)}
        {hit.matched_identifiers.map((id) => (
          <Badge key={id} tone="warning"><Hash className="size-3" aria-hidden />{id}</Badge>
        ))}
        <button
          type="button"
          onClick={() => setShowScores((s) => !s)}
          className="ml-auto inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"
          aria-expanded={showScores}
        >
          Scores <ChevronDown className={`size-3.5 transition-transform ${showScores ? 'rotate-180' : ''}`} aria-hidden />
        </button>
      </footer>

      {showScores && (
        <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-1.5 rounded-lg bg-slate-50 p-3 text-xs sm:grid-cols-3">
          {[
            ['Fusion rank', `#${hit.fusion_rank}`],
            ['Fusion score', formatScore(hit.fusion_score, 4)],
            ['Reranker score', formatScore(hit.reranker_score)],
            ['Semantic rank', hit.dense_rank !== null ? `#${hit.dense_rank}` : '—'],
            ['Keyword rank', hit.sparse_rank !== null ? `#${hit.sparse_rank}` : '—'],
            ['Exact ID rank', hit.exact_rank !== null ? `#${hit.exact_rank}` : '—'],
          ].map(([label, value]) => (
            <div key={label} className="flex justify-between gap-2">
              <dt className="text-slate-500">{label}</dt>
              <dd className="font-mono text-slate-800">{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </article>
  )
}
