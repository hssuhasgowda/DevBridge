import { FileText, Info, RefreshCw } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { toApiError } from '../api/client'
import { reconcileDocument, uploadDocument } from '../api/documentsApi'
import { EmptyState } from '../components/common/EmptyState'
import { Notice } from '../components/common/Notice'
import { PageHeader } from '../components/common/PageHeader'
import { Spinner } from '../components/common/Spinner'
import { UploadDropzone } from '../components/documents/UploadDropzone'
import { UploadQueue, type QueueItem } from '../components/documents/UploadQueue'
import { UploadResultCard } from '../components/documents/UploadResultCard'
import { useSession } from '../context/sessionContext'
import { useToast } from '../context/toastContext'
import { useDocumentTitle } from '../hooks/useDocumentTitle'
import type { UploadRecord } from '../types/session'
import { validatePdf } from '../utils/validation'

export function DocumentsPage() {
  useDocumentTitle('Documents')
  const { notify } = useToast()
  const { uploads, recordUpload, replaceUpload } = useSession()
  const [queue, setQueue] = useState<QueueItem[]>([])
  const [targetId, setTargetId] = useState('')
  const [reconcilingId, setReconcilingId] = useState<string | null>(null)
  const [manualId, setManualId] = useState('')
  const [manualBusy, setManualBusy] = useState(false)
  const running = useRef(false)
  const counter = useRef(0)
  const queueRef = useRef<QueueItem[]>([])

  const patch = (key: string, change: Partial<QueueItem>) => {
    queueRef.current = queueRef.current.map((i) => (i.key === key ? { ...i, ...change } : i))
    setQueue(queueRef.current)
  }

  const drain = async () => {
    if (running.current) return
    running.current = true
    try {
      for (;;) {
        const next = queueRef.current.find((i) => i.status === 'queued')
        if (!next) break
        patch(next.key, { status: 'uploading', progress: 0, error: undefined, code: null })
        const documentId = targetId.trim() ? Number(targetId) : undefined
        try {
          const result = await uploadDocument(next.file, {
            documentId,
            onProgress: (percent) => patch(next.key, { progress: percent, status: percent >= 100 ? 'processing' : 'uploading' }),
          })
          recordUpload({
            id: `${Date.now()}-${next.key}`,
            fileName: next.file.name,
            fileSize: next.file.size,
            uploadedAt: Date.now(),
            result,
          })
          queueRef.current = queueRef.current.filter((i) => i.key !== next.key)
          setQueue(queueRef.current)
          notify(
            result.status === 'unchanged' ? 'info' : 'success',
            result.status === 'unchanged' ? 'No changes detected' : 'Document indexed',
            `${next.file.name} · ${result.chunk_count} chunks`,
          )
        } catch (failure) {
          const error = toApiError(failure)
          patch(next.key, { status: 'error', error: error.message, code: error.code })
        }
      }
    } finally {
      running.current = false
    }
  }

  const enqueue = (files: File[]) => {
    const added: QueueItem[] = []
    for (const file of files) {
      const problem = validatePdf(file)
      if (problem) {
        notify('error', `${file.name} was not added`, problem)
        continue
      }
      counter.current += 1
      added.push({ key: `q${counter.current}`, file, status: 'queued', progress: 0 })
    }
    if (added.length === 0) return
    queueRef.current = [...queueRef.current, ...added]
    setQueue(queueRef.current)
    void drain()
  }

  const retry = (key: string) => {
    patch(key, { status: 'queued', error: undefined, code: null })
    void drain()
  }

  const remove = (key: string) => {
    queueRef.current = queueRef.current.filter((i) => i.key !== key)
    setQueue(queueRef.current)
  }

  const applyReconcile = async (documentId: number): Promise<UploadRecord['result']> => {
    const result = await reconcileDocument(documentId)
    notify('success', 'Reconciliation finished', `Document #${documentId} is consistent (${result.chunk_count} chunks).`)
    return result
  }

  const reconcileRecord = async (record: UploadRecord) => {
    setReconcilingId(record.id)
    try {
      const result = await applyReconcile(record.result.document_id)
      replaceUpload({ ...record, result })
    } catch (failure) {
      notify('error', 'Reconciliation failed', toApiError(failure).message)
    } finally {
      setReconcilingId(null)
    }
  }

  const reconcileManual = async (event: FormEvent) => {
    event.preventDefault()
    const id = Number(manualId)
    if (!Number.isInteger(id) || id < 1) return
    setManualBusy(true)
    try {
      await applyReconcile(id)
      setManualId('')
    } catch (failure) {
      notify('error', 'Reconciliation failed', toApiError(failure).message)
    } finally {
      setManualBusy(false)
    }
  }

  const targetInvalid = targetId.trim() !== '' && !/^[1-9]\d*$/.test(targetId.trim())
  const busy = queue.some((i) => i.status === 'uploading' || i.status === 'processing')

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-8">
      <PageHeader
        title="Documents"
        description="Upload PDFs. DevBridge extracts the text, splits it into chunks and indexes them so search and the assistant can cite them."
      />

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="space-y-4 lg:col-span-3">
          <UploadDropzone onFiles={enqueue} />
          <UploadQueue items={queue} onRemove={remove} onRetry={retry} />

          <details className="card group px-5 py-3.5">
            <summary className="cursor-pointer list-none text-sm font-medium text-slate-700 select-none">
              Advanced: upload as a new version of an existing document
            </summary>
            <div className="mt-3">
              <label htmlFor="target-doc" className="field-label">Existing document ID</label>
              <input
                id="target-doc"
                inputMode="numeric"
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
                placeholder="Leave empty to match by file name"
                className={`input max-w-xs ${targetInvalid ? 'input-error' : ''}`}
                aria-invalid={targetInvalid}
              />
              <p className={targetInvalid ? 'field-error' : 'field-hint'}>
                {targetInvalid ? 'Enter a positive whole number.' : 'Sent as document_id. The backend rejects a file whose name does not match that document.'}
              </p>
            </div>
          </details>
        </div>

        <aside className="space-y-4 lg:col-span-2">
          <Notice title="No document history from the server">
            The backend can upload and reconcile documents but has no endpoint to list them. Results below come from uploads
            made in this browser tab and clear when it closes.
          </Notice>
          <form onSubmit={reconcileManual} className="card p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold"><RefreshCw className="size-4 text-brand-600" aria-hidden /> Reconcile by document ID</h2>
            <p className="mt-1 text-xs text-slate-500">
              If an upload stopped part-way (for example the embedding or vector store was unavailable), reconcile finishes it.
            </p>
            <div className="mt-3 flex gap-2">
              <input
                value={manualId}
                onChange={(e) => setManualId(e.target.value)}
                inputMode="numeric"
                placeholder="Document ID"
                aria-label="Document ID to reconcile"
                className="input"
              />
              <button type="submit" className="btn-secondary shrink-0" disabled={manualBusy || !/^[1-9]\d*$/.test(manualId.trim())}>
                {manualBusy && <Spinner className="size-4" />} Reconcile
              </button>
            </div>
          </form>
        </aside>
      </div>

      <section className="mt-10" aria-labelledby="session-uploads">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="session-uploads" className="text-lg font-semibold">Uploaded this session</h2>
          {uploads.length > 0 && <span className="text-sm text-slate-500">{uploads.length} {uploads.length === 1 ? 'file' : 'files'}</span>}
        </div>
        {uploads.length === 0 ? (
          <div className="card">
            <EmptyState
              compact
              icon={busy ? Info : FileText}
              title={busy ? 'Processing your upload…' : 'Nothing uploaded in this session'}
              description="Indexed documents appear here with their version, chunk and embedding counts."
            />
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {uploads.map((record) => (
              <UploadResultCard key={record.id} record={record} reconciling={reconcilingId === record.id} onReconcile={reconcileRecord} />
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
