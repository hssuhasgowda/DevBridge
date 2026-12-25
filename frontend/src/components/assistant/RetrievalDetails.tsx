import { ChevronDown, Telescope } from 'lucide-react'
import { useState } from 'react'
import type { AskResponse } from '../../types/api'
import { formatMs } from '../../utils/format'

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4 border-b border-line/70 py-1.5 last:border-0">
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-right font-mono text-slate-800">{value}</dd>
    </div>
  )
}

export function RetrievalDetails({ response }: { response: AskResponse }) {
  const [open, setOpen] = useState(false)
  const { retrieval, generation } = response
  const timings = retrieval.timings_ms ?? {}

  return (
    <div className="mt-3">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800">
        <Telescope className="size-3.5" aria-hidden /> How this answer was produced
        <ChevronDown className={`size-3.5 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden />
      </button>
      {open && (
        <div className="mt-2 grid animate-fade-in gap-4 rounded-xl border border-line bg-slate-50/70 p-4 text-xs sm:grid-cols-2">
          <div>
            <h4 className="mb-1 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">Retrieval</h4>
            <dl>
              <Row label="Query type" value={(retrieval.query_kind ?? '—').replace(/_/g, ' ')} />
              <Row label="Passages retrieved" value={String(retrieval.hits_retrieved ?? '—')} />
              <Row label="Passages sent to model" value={String(retrieval.evidence_used ?? '—')} />
              <Row label="Omitted (token budget)" value={String(retrieval.evidence_omitted ?? '—')} />
              <Row label="Reranked" value={retrieval.reranked ? 'yes' : 'no'} />
              {retrieval.identifiers && retrieval.identifiers.length > 0 && <Row label="Identifiers" value={retrieval.identifiers.join(', ')} />}
              {timings.total !== undefined && <Row label="Retrieval time" value={formatMs(timings.total)} />}
            </dl>
            {retrieval.queries_used && retrieval.queries_used.length > 0 && (
              <p className="mt-2 text-slate-500">Searched for: {retrieval.queries_used.map((q) => `“${q}”`).join(', ')}</p>
            )}
          </div>
          <div>
            <h4 className="mb-1 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">Generation</h4>
            <dl>
              <Row label="Model called" value={generation.called_model === false ? 'no' : 'yes'} />
              {generation.model && <Row label="Model" value={generation.model} />}
              {generation.latency_ms !== undefined && <Row label="Latency" value={formatMs(generation.latency_ms)} />}
              {generation.provider_input_tokens != null && <Row label="Input tokens" value={String(generation.provider_input_tokens)} />}
              {generation.provider_output_tokens != null && <Row label="Output tokens" value={String(generation.provider_output_tokens)} />}
              {generation.stop_reason && <Row label="Stop reason" value={generation.stop_reason} />}
              {generation.history_messages_included !== undefined && (
                <Row label="History included / dropped" value={`${generation.history_messages_included} / ${generation.history_messages_dropped ?? 0}`} />
              )}
              {generation.prompt_version && <Row label="Prompt" value={generation.prompt_version} />}
            </dl>
          </div>
        </div>
      )}
    </div>
  )
}
