import { ArrowRight, MessageSquareOff, MessagesSquare, Sparkles, Trash2, UserRound } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError, toApiError } from '../api/client'
import { deleteConversation, getConversation } from '../api/conversationsApi'
import { Badge } from '../components/common/Badge'
import { ConfirmDialog } from '../components/common/ConfirmDialog'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { Notice } from '../components/common/Notice'
import { PageHeader } from '../components/common/PageHeader'
import { CardSkeleton } from '../components/common/Skeleton'
import { Spinner } from '../components/common/Spinner'
import { useSession } from '../context/sessionContext'
import { useToast } from '../context/toastContext'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import type { ConversationResponse } from '../types/api'
import type { SessionConversation } from '../types/session'
import { formatDateTime, formatTime } from '../utils/format'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function ConversationsPage() {
  useDocumentTitle('Conversations')
  const navigate = useNavigate()
  const { notify } = useToast()
  const { conversations, recordConversation, forgetConversation } = useSession()
  const [selected, setSelected] = useState<SessionConversation | null>(null)
  const [tick, setTick] = useState(0)
  // The latest fetch outcome, tagged with the request it answers.
  const [result, setResult] = useState<{ key: string; detail?: ConversationResponse; error?: ApiError } | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [manualId, setManualId] = useState('')
  const [manualProject, setManualProject] = useState('')
  const [manualBusy, setManualBusy] = useState(false)

  // Show the chosen conversation, or the newest one until the user picks.
  const active = conversations.find((c) => c.id === selected?.id) ?? selected ?? conversations[0] ?? null
  const activeId = active?.id
  const activeProject = active?.projectId
  const requestKey = activeId ? `${activeId}:${tick}` : ''
  const resultRef = useRef(result)
  useEffect(() => {
    resultRef.current = result
  })

  useEffect(() => {
    if (!activeId || activeProject === undefined || resultRef.current?.key === requestKey) return
    let current = true
    getConversation(activeId, activeProject).then(
      (found) => current && setResult({ key: requestKey, detail: found }),
      (failure: unknown) => current && setResult({ key: requestKey, error: toApiError(failure) }),
    )
    return () => {
      current = false
    }
  }, [activeId, activeProject, requestKey])

  const settled = result?.key === requestKey ? result : null
  const loading = Boolean(active) && !settled
  const detail = settled?.detail ?? null
  const error = settled?.error ?? null

  const remove = async () => {
    if (!active) return
    setDeleteBusy(true)
    try {
      await deleteConversation(active.id, active.projectId)
      notify('success', 'Conversation deleted')
    } catch (failure) {
      const apiError = toApiError(failure)
      if (apiError.status !== 404) {
        notify('error', 'Could not delete conversation', apiError.message)
        setDeleteBusy(false)
        return
      }
      notify('info', 'Conversation was already gone', 'It no longer exists on the server, so it was removed from this list.')
    }
    forgetConversation(active.id)
    setSelected(null)
    setConfirming(false)
    setDeleteBusy(false)
  }

  const openManual = async (event: FormEvent) => {
    event.preventDefault()
    const projectId = Number(manualProject)
    if (!UUID.test(manualId.trim()) || !Number.isInteger(projectId) || projectId < 1) return
    setManualBusy(true)
    try {
      const found = await getConversation(manualId.trim(), projectId)
      const first = found.messages.find((m) => m.role === 'user')
      const entry: SessionConversation = {
        id: found.conversation_id,
        projectId: found.project_id,
        title: first?.content.slice(0, 120) ?? 'Conversation',
        createdAt: Date.now(),
        updatedAt: Date.now(),
      }
      recordConversation(entry.id, entry.projectId, entry.title)
      setResult({ key: `${entry.id}:${tick}`, detail: found })
      setSelected(entry)
      setManualId('')
    } catch (failure) {
      notify('error', 'Conversation not found', toApiError(failure).message)
    } finally {
      setManualBusy(false)
    }
  }

  const manualValid = UUID.test(manualId.trim()) && /^[1-9]\d*$/.test(manualProject.trim())

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-8">
      <PageHeader title="Conversations" description="Assistant conversations started in this browser tab. Messages are loaded live from the server." />

      <div className="mb-6">
        <Notice title="The server cannot list conversations">
          DevBridge stores conversations but has no endpoint to list them, so this page tracks the ones you create during this
          session. Closing the tab forgets the list; a conversation ID and its project ID can bring one back.
        </Notice>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <aside className="space-y-4 lg:col-span-1">
          <div className="card overflow-hidden">
            <h2 className="border-b border-line px-4 py-3 text-sm font-semibold">This session ({conversations.length})</h2>
            {conversations.length === 0 ? (
              <EmptyState
                compact
                icon={MessagesSquare}
                title="No conversations yet"
                description="Ask the assistant a question and the conversation shows up here."
                action={<Link to="/assistant" className="btn-primary btn-sm"><Sparkles className="size-3.5" /> Open assistant</Link>}
              />
            ) : (
              <ul className="max-h-[28rem] divide-y divide-line overflow-y-auto">
                {conversations.map((c) => (
                  <li key={c.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(c)}
                      aria-current={active?.id === c.id}
                      className={`block w-full px-4 py-3 text-left transition-colors ${active?.id === c.id ? 'bg-brand-50' : 'hover:bg-slate-50'}`}
                    >
                      <p className="line-clamp-2 text-sm font-medium text-slate-900">{c.title}</p>
                      <p className="mt-1 text-xs text-slate-500">{formatDateTime(c.updatedAt)} · project #{c.projectId}</p>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <form onSubmit={openManual} className="card space-y-3 p-4">
            <h2 className="text-sm font-semibold">Open by ID</h2>
            <div>
              <label htmlFor="c-id" className="field-label">Conversation ID</label>
              <input id="c-id" value={manualId} onChange={(e) => setManualId(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000" className="input font-mono text-xs" spellCheck={false} />
            </div>
            <div>
              <label htmlFor="c-project" className="field-label">Project ID</label>
              <input id="c-project" inputMode="numeric" value={manualProject} onChange={(e) => setManualProject(e.target.value)} placeholder="e.g. 2" className="input w-28" />
            </div>
            <button type="submit" className="btn-secondary w-full" disabled={!manualValid || manualBusy}>
              {manualBusy && <Spinner className="size-4" />} Open conversation
            </button>
          </form>
        </aside>

        <section className="lg:col-span-2" aria-live="polite">
          {!active && (
            <div className="card"><EmptyState icon={MessageSquareOff} title="Select a conversation" description="Choose one from the list to read it here." /></div>
          )}
          {active && loading && <div className="space-y-3"><CardSkeleton lines={4} /><CardSkeleton lines={3} /></div>}
          {active && !loading && error && (
            error.status === 404 ? (
              <div className="card">
                <EmptyState
                  icon={MessageSquareOff}
                  title="Conversation unavailable"
                  description="It was deleted or does not exist on the server. You can remove it from this list."
                  action={<button type="button" className="btn-secondary" onClick={() => { forgetConversation(active.id); setSelected(null) }}>Remove from list</button>}
                />
              </div>
            ) : (
              <ErrorState error={error} onRetry={() => setTick((t) => t + 1)} />
            )
          )}
          {active && !loading && detail && (
            <div className="card">
              <header className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-4">
                <div className="min-w-0 flex-1">
                  <h2 className="truncate text-base font-semibold">{active.title}</h2>
                  <p className="mt-0.5 truncate font-mono text-xs text-slate-400">{detail.conversation_id}</p>
                </div>
                <Badge>{detail.messages.length} messages</Badge>
                <button type="button" className="btn-primary btn-sm" onClick={() => navigate(`/assistant?conversation=${detail.conversation_id}&project=${detail.project_id}`)}>
                  Continue <ArrowRight className="size-3.5" />
                </button>
                <button type="button" className="btn-secondary btn-sm hover:text-red-600" onClick={() => setConfirming(true)}>
                  <Trash2 className="size-3.5" /> Delete
                </button>
              </header>

              {detail.summary && (
                <div className="border-b border-line bg-slate-50 px-5 py-3 text-sm">
                  <p className="mb-1 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">Rolling summary of earlier turns</p>
                  <p className="text-slate-600">{detail.summary}</p>
                </div>
              )}

              <ol className="space-y-5 px-5 py-5">
                {detail.messages.map((m) => {
                  const user = m.role === 'user'
                  const status = typeof m.details?.status === 'string' ? m.details.status : null
                  return (
                    <li key={m.sequence} className="flex gap-3">
                      <span className={`mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full ${user ? 'bg-slate-200 text-slate-600' : 'bg-brand-100 text-brand-700'}`}>
                        {user ? <UserRound className="size-3.5" aria-hidden /> : <Sparkles className="size-3.5" aria-hidden />}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                          <span className="font-medium text-slate-700">{user ? 'You' : 'Assistant'}</span>
                          <span>{formatTime(m.created_at)}</span>
                          {status === 'insufficient_evidence' && <Badge tone="warning">Insufficient evidence</Badge>}
                        </p>
                        <p className="mt-1 text-sm leading-relaxed whitespace-pre-wrap text-slate-700">{m.content}</p>
                      </div>
                    </li>
                  )
                })}
              </ol>
            </div>
          )}
        </section>
      </div>

      <ConfirmDialog
        open={confirming}
        title="Delete this conversation?"
        message="It will disappear from reads and from later prompts. The server keeps the rows (soft delete), and this cannot be undone from the interface."
        confirmLabel="Delete conversation"
        busy={deleteBusy}
        onConfirm={remove}
        onCancel={() => setConfirming(false)}
      />
    </div>
  )
}
