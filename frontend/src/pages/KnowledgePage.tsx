import { Database, Plus, Search, SearchX } from 'lucide-react'
import { useMemo, useState } from 'react'
import { deleteKnowledge, createKnowledge, listKnowledge, updateKnowledge } from '../api/knowledgeApi'
import { toApiError } from '../api/client'
import { ConfirmDialog } from '../components/common/ConfirmDialog'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { Modal } from '../components/common/Modal'
import { PageHeader } from '../components/common/PageHeader'
import { CardSkeleton } from '../components/common/Skeleton'
import { KnowledgeCard } from '../components/knowledge/KnowledgeCard'
import { KnowledgeDetail } from '../components/knowledge/KnowledgeDetail'
import { KnowledgeForm } from '../components/knowledge/KnowledgeForm'
import { useToast } from '../context/toastContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import type { KnowledgeInput, KnowledgeRecord } from '../types/api'

type FormMode = { kind: 'create' } | { kind: 'edit'; record: KnowledgeRecord } | null

export function KnowledgePage() {
  useDocumentTitle('Knowledge Base')
  const { notify } = useToast()
  const { data, error, loading, reload, setData } = useAsyncData(listKnowledge)
  const [filter, setFilter] = useState('')
  const [technology, setTechnology] = useState('')
  const [form, setForm] = useState<FormMode>(null)
  const [formBusy, setFormBusy] = useState(false)
  const [viewing, setViewing] = useState<KnowledgeRecord | null>(null)
  const [deleting, setDeleting] = useState<KnowledgeRecord | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)

  const records = useMemo(() => data ?? [], [data])
  const technologies = useMemo(() => [...new Set(records.map((r) => r.technology))].sort(), [records])
  const visible = useMemo(() => {
    const needle = filter.trim().toLowerCase()
    return [...records]
      .sort((a, b) => b.id - a.id)
      .filter((r) => !technology || r.technology === technology)
      .filter(
        (r) =>
          !needle ||
          [r.title, r.technology, r.module, r.problem, r.solution].some((v) => v.toLowerCase().includes(needle)),
      )
  }, [records, filter, technology])

  const save = async (values: KnowledgeInput) => {
    if (form?.kind === 'edit') {
      const updated = await updateKnowledge(form.record.id, values)
      setData((current) => (current ?? []).map((r) => (r.id === updated.id ? updated : r)))
      notify('success', 'Record updated', updated.title)
    } else {
      const created = await createKnowledge(values)
      setData((current) => [...(current ?? []), created])
      notify('success', 'Record created', created.title)
    }
    setForm(null)
  }

  const confirmDelete = async () => {
    if (!deleting) return
    setDeleteBusy(true)
    try {
      await deleteKnowledge(deleting.id)
      setData((current) => (current ?? []).filter((r) => r.id !== deleting.id))
      notify('success', 'Record deleted', deleting.title)
      setDeleting(null)
      setViewing(null)
    } catch (failure) {
      const apiError = toApiError(failure)
      notify('error', 'Could not delete record', apiError.message)
      if (apiError.status === 404) {
        setDeleting(null)
        reload()
      }
    } finally {
      setDeleteBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-8">
      <PageHeader
        title="Knowledge Base"
        description="Structured implementation records your team can reuse: the problem, the solution and where it applies."
        actions={
          <button type="button" className="btn-primary" onClick={() => setForm({ kind: 'create' })}>
            <Plus className="size-4" /> Add knowledge
          </button>
        }
      />

      {loading && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => <CardSkeleton key={i} />)}
        </div>
      )}

      {!loading && error && <ErrorState error={error} onRetry={reload} />}

      {!loading && !error && records.length === 0 && (
        <div className="card">
          <EmptyState
            icon={Database}
            title="No knowledge records yet"
            description="Capture the first implementation: what the problem was and how it was solved. Records are stored in the default project."
            action={<button type="button" className="btn-primary" onClick={() => setForm({ kind: 'create' })}><Plus className="size-4" /> Add the first record</button>}
          />
        </div>
      )}

      {!loading && !error && records.length > 0 && (
        <>
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <div className="relative min-w-60 flex-1 sm:max-w-md">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" aria-hidden />
              <input
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                className="input pl-9"
                placeholder="Filter records…"
                aria-label="Filter knowledge records"
              />
            </div>
            <select
              value={technology}
              onChange={(e) => setTechnology(e.target.value)}
              className="input w-auto"
              aria-label="Filter by technology"
            >
              <option value="">All technologies</option>
              {technologies.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <p className="ml-auto text-sm text-slate-500">
              {visible.length} of {records.length} {records.length === 1 ? 'record' : 'records'}
            </p>
          </div>

          {visible.length === 0 ? (
            <div className="card">
              <EmptyState
                compact
                icon={SearchX}
                title="No records match"
                description="Try a different search term or clear the technology filter."
                action={<button type="button" className="btn-secondary" onClick={() => { setFilter(''); setTechnology('') }}>Clear filters</button>}
              />
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {visible.map((record) => (
                <KnowledgeCard
                  key={record.id}
                  record={record}
                  onOpen={() => setViewing(record)}
                  onEdit={() => setForm({ kind: 'edit', record })}
                  onDelete={() => setDeleting(record)}
                />
              ))}
            </div>
          )}
        </>
      )}

      <Modal
        open={form !== null}
        title={form?.kind === 'edit' ? 'Edit knowledge record' : 'Add knowledge'}
        description={form?.kind === 'edit' ? `Record #${form.record.id}` : 'Describe an implementation your team can reuse.'}
        onClose={() => !formBusy && setForm(null)}
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setForm(null)} disabled={formBusy}>Cancel</button>
            <button type="submit" form="knowledge-form" className="btn-primary" disabled={formBusy}>
              {form?.kind === 'edit' ? 'Save changes' : 'Create record'}
            </button>
          </>
        }
      >
        {form && (
          <KnowledgeForm
            formId="knowledge-form"
            initial={form.kind === 'edit' ? form.record : undefined}
            onSubmit={save}
            onBusyChange={setFormBusy}
          />
        )}
      </Modal>

      <KnowledgeDetail
        record={viewing}
        onClose={() => setViewing(null)}
        onEdit={(record) => { setViewing(null); setForm({ kind: 'edit', record }) }}
        onDelete={(record) => setDeleting(record)}
      />

      <ConfirmDialog
        open={deleting !== null}
        title="Delete this record?"
        message={deleting ? `"${deleting.title}" will be removed from the knowledge base. It is soft-deleted on the server, but it will no longer appear here.` : ''}
        confirmLabel="Delete record"
        busy={deleteBusy}
        onConfirm={confirmDelete}
        onCancel={() => setDeleting(null)}
      />
    </div>
  )
}
