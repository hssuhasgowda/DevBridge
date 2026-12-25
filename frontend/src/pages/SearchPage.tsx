import { Gauge, Search as SearchIcon, SearchX, SlidersHorizontal } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApiError, toApiError } from '../api/client'
import { search } from '../api/searchApi'
import { Badge } from '../components/common/Badge'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { Notice } from '../components/common/Notice'
import { PageHeader } from '../components/common/PageHeader'
import { CardSkeleton } from '../components/common/Skeleton'
import { Spinner } from '../components/common/Spinner'
import { SearchResultCard } from '../components/search/SearchResultCard'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import type { SearchRequest, SearchResponse } from '../types/api'
import { formatMs } from '../utils/format'
import { describeDegraded } from '../utils/labels'
import { SEARCH_MAX_QUERY_CHARS } from '../utils/validation'

const EXAMPLES = [
  'How do we retry failed notifications?',
  'duplicate invoice validation approach',
  'database migration rollback steps',
  'authentication token expiry handling',
]

function parseIds(raw: string): number[] | null | 'invalid' {
  const trimmed = raw.trim()
  if (!trimmed) return null
  const parts = trimmed.split(/[\s,]+/)
  const ids = parts.map(Number)
  if (ids.some((n) => !Number.isInteger(n) || n < 1) || ids.length > 50) return 'invalid'
  return ids
}

export function SearchPage() {
  useDocumentTitle('Search')
  const [params, setParams] = useSearchParams()
  const initial = params.get('q') ?? ''
  const [query, setQuery] = useState(initial)
  const [rerank, setRerank] = useState(true)
  const [limit, setLimit] = useState('10')
  const [projectId, setProjectId] = useState('')
  const [documentIds, setDocumentIds] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [response, setResponse] = useState<SearchResponse | null>(null)
  const controllerRef = useRef<AbortController | null>(null)
  const filtersInvalid = parseIds(documentIds) === 'invalid' || (projectId.trim() !== '' && !/^[1-9]\d*$/.test(projectId.trim()))

  const run = useCallback(async (text: string) => {
    const trimmed = text.trim()
    if (!trimmed) return
    const ids = parseIds(documentIds)
    if (ids === 'invalid' || (projectId.trim() !== '' && !/^[1-9]\d*$/.test(projectId.trim()))) return
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller
    const request: SearchRequest = { query: trimmed, rerank }
    if (projectId.trim()) request.project_id = Number(projectId)
    if (ids) request.document_ids = ids
    const parsedLimit = Number(limit)
    if (Number.isInteger(parsedLimit) && parsedLimit >= 1 && parsedLimit <= 50) request.limit = parsedLimit
    setLoading(true)
    setError(null)
    try {
      setResponse(await search(request, controller.signal))
    } catch (failure) {
      const apiError = toApiError(failure)
      if (apiError.code !== 'cancelled') {
        setError(apiError)
        setResponse(null)
      }
    } finally {
      if (controllerRef.current === controller) setLoading(false)
    }
  }, [documentIds, limit, projectId, rerank])

  const runRef = useRef(run)
  useEffect(() => {
    runRef.current = run
  })

  // Keep the input in step with the URL (global search bar, shared link) and
  // run the search it carries. The input sync happens during render.
  const urlQuery = params.get('q') ?? ''
  const [syncedUrlQuery, setSyncedUrlQuery] = useState(urlQuery)
  if (syncedUrlQuery !== urlQuery) {
    setSyncedUrlQuery(urlQuery)
    if (urlQuery) setQuery(urlQuery)
  }

  useEffect(() => {
    if (urlQuery) void runRef.current(urlQuery)
  }, [urlQuery])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const trimmed = query.trim()
    if (!trimmed) return
    if (params.get('q') === trimmed) void run(trimmed)
    else setParams({ q: trimmed })
  }

  const pickExample = (example: string) => {
    setQuery(example)
    setParams({ q: example })
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-8">
      <PageHeader
        title="Search"
        description="Hybrid search over ingested PDFs: semantic and keyword retrieval, exact ticket identifiers, and optional reranking."
      />

      <form onSubmit={submit} role="search" className="card p-3 sm:p-4">
        <div className="flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <SearchIcon className="pointer-events-none absolute top-1/2 left-3.5 size-5 -translate-y-1/2 text-slate-400" aria-hidden />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              maxLength={SEARCH_MAX_QUERY_CHARS}
              className="input py-3 pl-11 text-base"
              placeholder="Search engineering knowledge…"
              aria-label="Search query"
              autoFocus
            />
          </div>
          <button type="submit" className="btn-primary px-6 py-3" disabled={loading || !query.trim() || filtersInvalid}>
            {loading ? <Spinner className="size-4" /> : <SearchIcon className="size-4" />} Search
          </button>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 px-1">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={rerank} onChange={(e) => setRerank(e.target.checked)} className="size-4 rounded border-slate-300 accent-brand-600" />
            Rerank results
            <span className="text-xs text-slate-400">(cross-encoder, slower, more precise)</span>
          </label>
        </div>

        <details className="mt-2 px-1">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 py-1 text-sm font-medium text-slate-600 select-none hover:text-slate-900">
            <SlidersHorizontal className="size-4" aria-hidden /> Filters
          </summary>
          <div className="mt-3 grid gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="f-limit" className="field-label">Result limit</label>
              <input id="f-limit" type="number" min={1} max={50} value={limit} onChange={(e) => setLimit(e.target.value)} className="input" />
              <p className="field-hint">1 to 50. There is no pagination.</p>
            </div>
            <div>
              <label htmlFor="f-project" className="field-label">Project ID</label>
              <input id="f-project" inputMode="numeric" value={projectId} onChange={(e) => setProjectId(e.target.value)} placeholder="Default project" className="input" />
            </div>
            <div>
              <label htmlFor="f-docs" className="field-label">Document IDs</label>
              <input id="f-docs" value={documentIds} onChange={(e) => setDocumentIds(e.target.value)} placeholder="e.g. 3, 7" className={`input ${parseIds(documentIds) === 'invalid' ? 'input-error' : ''}`} />
              <p className={parseIds(documentIds) === 'invalid' ? 'field-error' : 'field-hint'}>
                {parseIds(documentIds) === 'invalid' ? 'Use up to 50 positive whole numbers.' : 'Comma separated.'}
              </p>
            </div>
          </div>
        </details>
      </form>

      <div className="mt-6" aria-live="polite">
        {loading && (
          <div className="space-y-4">{[0, 1, 2].map((i) => <CardSkeleton key={i} lines={4} />)}</div>
        )}

        {!loading && error && <ErrorState error={error} onRetry={() => void run(query)} title={error.status === 503 ? 'Search is unavailable' : undefined} />}

        {!loading && !error && !response && (
          <div className="card">
            <EmptyState
              icon={SearchIcon}
              title="Search your documents"
              description="Ask in natural language or paste a ticket identifier. Results are passages from uploaded PDFs with their page numbers."
              action={
                <div className="flex max-w-xl flex-wrap justify-center gap-2">
                  {EXAMPLES.map((example) => (
                    <button key={example} type="button" onClick={() => pickExample(example)} className="rounded-full border border-line bg-slate-50 px-3 py-1.5 text-sm text-slate-700 transition-colors hover:border-brand-300 hover:bg-brand-50 hover:text-brand-800">
                      {example}
                    </button>
                  ))}
                </div>
              }
            />
          </div>
        )}

        {!loading && !error && response && (
          <>
            <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
              <p className="font-medium text-slate-900">
                {response.results.length} {response.results.length === 1 ? 'result' : 'results'}
              </p>
              <Badge>{response.query_kind.replace(/_/g, ' ')}</Badge>
              {response.reranked && <Badge tone="brand"><Gauge className="size-3" aria-hidden />Reranked</Badge>}
              {response.identifiers.map((id) => <Badge key={id} tone="warning">{id}</Badge>)}
              <span className="ml-auto text-xs text-slate-500">
                {response.timings_ms.total !== undefined && `${formatMs(response.timings_ms.total)} · `}project #{response.project_id}
              </span>
            </div>

            {response.degraded.length > 0 && (
              <div className="mb-4">
                <Notice tone="warning" title="Results may be less precise">
                  <ul className="list-disc pl-4">{response.degraded.map((d) => <li key={d}>{describeDegraded(d)}</li>)}</ul>
                </Notice>
              </div>
            )}

            {response.results.length === 0 ? (
              <div className="card">
                <EmptyState icon={SearchX} title="No matching passages" description="Nothing in the indexed documents matched. Try different wording, or upload the relevant document first." />
              </div>
            ) : (
              <div className="space-y-4">
                {response.results.map((hit, index) => (
                  <SearchResultCard key={hit.chunk_id} hit={hit} query={response.query} position={index + 1} />
                ))}
              </div>
            )}

            {response.queries_used.length > 1 && (
              <p className="mt-4 text-xs text-slate-500">
                The query was split into {response.queries_used.length} parts: {response.queries_used.map((q) => `“${q}”`).join(', ')}.
              </p>
            )}
          </>
        )}
      </div>
    </div>
  )
}
