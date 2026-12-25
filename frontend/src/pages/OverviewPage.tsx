import { ArrowRight, Database, FileText, FileUp, MessagesSquare } from 'lucide-react'
import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { listKnowledge } from '../api/knowledgeApi'
import { Badge } from '../components/common/Badge'
import { EmptyState } from '../components/common/EmptyState'
import { Notice } from '../components/common/Notice'
import { Skeleton } from '../components/common/Skeleton'
import { QuickActions } from '../components/dashboard/QuickActions'
import { StatCard } from '../components/dashboard/StatCard'
import { TechnologyChart } from '../components/dashboard/TechnologyChart'
import { useSession } from '../context/sessionContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import { truncate } from '../utils/format'

const STEPS = [
  { n: 1, title: 'Capture', text: 'Upload PDFs and record implementations.' },
  { n: 2, title: 'Retrieve', text: 'Hybrid search finds the passages that matter.' },
  { n: 3, title: 'Answer', text: 'The assistant replies with numbered citations.' },
]

export function OverviewPage() {
  useDocumentTitle('Overview')
  const { data, error, loading } = useAsyncData(listKnowledge)
  const { uploads, conversations } = useSession()
  const records = useMemo(() => data ?? [], [data])

  const byTechnology = useMemo(() => {
    const counts = new Map<string, number>()
    for (const r of records) counts.set(r.technology, (counts.get(r.technology) ?? 0) + 1)
    return [...counts.entries()].map(([technology, count]) => ({ technology, count })).sort((a, b) => b.count - a.count).slice(0, 8)
  }, [records])
  const recent = useMemo(() => [...records].sort((a, b) => b.id - a.id).slice(0, 5), [records])

  return (
    <div className="mx-auto max-w-7xl space-y-8 px-4 py-8 sm:px-8">
      <section className="relative overflow-hidden rounded-2xl bg-ink-900 px-6 py-8 text-white sm:px-10 sm:py-10">
        <div className="pointer-events-none absolute -top-24 -right-16 size-72 rounded-full bg-brand-600/25 blur-3xl" aria-hidden />
        <div className="relative max-w-2xl">
          <span className="inline-flex items-center rounded-md bg-white/10 px-2 py-0.5 text-xs font-medium text-brand-200 ring-1 ring-white/15 ring-inset">Engineering knowledge. Connected.</span>
          <h1 className="mt-4 text-3xl font-semibold text-white sm:text-4xl">Welcome to DevBridge</h1>
          <p className="mt-3 text-[15px] leading-relaxed text-ink-200">
            DevBridge turns your team’s engineering documents and implementation notes into answers you can verify. Upload
            PDFs, search them, and ask questions. Every answer points back to the page it came from, and the assistant says so
            when the evidence is not there.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link to="/assistant" className="btn bg-white text-ink-900 hover:bg-brand-50">Ask the assistant <ArrowRight className="size-4" /></Link>
            <Link to="/documents" className="btn border border-white/20 text-white hover:bg-white/10"><FileUp className="size-4" /> Upload a document</Link>
          </div>
        </div>
        <ol className="relative mt-8 grid gap-4 border-t border-white/10 pt-6 sm:grid-cols-3">
          {STEPS.map((s) => (
            <li key={s.n} className="flex gap-3">
              <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-brand-500/30 text-xs font-semibold text-brand-200">{s.n}</span>
              <div><p className="text-sm font-semibold">{s.title}</p><p className="text-xs text-ink-300">{s.text}</p></div>
            </li>
          ))}
        </ol>
      </section>

      {error && <Notice tone="warning" title="Live statistics are unavailable">{error.message}</Notice>}

      <section aria-label="Statistics" className="grid gap-4 sm:grid-cols-3">
        <StatCard icon={Database} label="Knowledge records" value={error ? null : records.length} loading={loading} unavailable={Boolean(error)} caption="Stored in the default project" />
        <StatCard icon={FileText} label="Documents uploaded" value={uploads.length} caption="This browser session. The server has no document list." />
        <StatCard icon={MessagesSquare} label="Conversations" value={conversations.length} caption="This browser session. The server has no conversation list." />
      </section>

      <section aria-labelledby="quick-actions">
        <h2 id="quick-actions" className="mb-3 text-lg font-semibold">Quick actions</h2>
        <QuickActions />
      </section>

      <div className="grid gap-6 lg:grid-cols-5">
        <section className="card lg:col-span-3" aria-labelledby="recent">
          <header className="flex items-center justify-between border-b border-line px-5 py-4">
            <h2 id="recent" className="text-base font-semibold">Recent knowledge</h2>
            <Link to="/knowledge" className="text-sm font-medium text-brand-700 hover:underline">View all</Link>
          </header>
          {loading ? (
            <div className="space-y-4 p-5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}</div>
          ) : error ? (
            <EmptyState compact icon={Database} title="Could not load records" description="Start the backend and refresh to see your latest records." />
          ) : recent.length === 0 ? (
            <EmptyState compact icon={Database} title="No records yet" description="Add the first implementation to start building your knowledge base." action={<Link to="/knowledge" className="btn-primary btn-sm">Add knowledge</Link>} />
          ) : (
            <ul className="divide-y divide-line">
              {recent.map((r) => (
                <li key={r.id}>
                  <Link to="/knowledge" className="flex items-start gap-3 px-5 py-3.5 transition-colors hover:bg-slate-50">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-900">{r.title}</p>
                      <p className="mt-0.5 truncate text-xs text-slate-500">{truncate(r.problem, 110)}</p>
                    </div>
                    <Badge tone="brand" className="shrink-0">{r.technology}</Badge>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card lg:col-span-2" aria-labelledby="by-tech">
          <header className="border-b border-line px-5 py-4">
            <h2 id="by-tech" className="text-base font-semibold">Records by technology</h2>
            <p className="text-xs text-slate-500">Counted from your knowledge base</p>
          </header>
          <div className="p-5">
            {loading ? <Skeleton className="h-40 w-full" /> : byTechnology.length === 0 ? (
              <EmptyState compact icon={Database} title="Nothing to chart yet" description={error ? 'Records could not be loaded.' : 'The chart appears once records exist.'} />
            ) : <TechnologyChart data={byTechnology} />}
          </div>
        </section>
      </div>
    </div>
  )
}
