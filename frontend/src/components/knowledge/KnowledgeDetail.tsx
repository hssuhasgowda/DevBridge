import { Pencil, Trash2 } from 'lucide-react'
import type { KnowledgeRecord } from '../../types/api'
import { Badge } from '../common/Badge'
import { Modal } from '../common/Modal'

interface KnowledgeDetailProps {
  record: KnowledgeRecord | null
  onClose: () => void
  onEdit: (record: KnowledgeRecord) => void
  onDelete: (record: KnowledgeRecord) => void
}

export function KnowledgeDetail({ record, onClose, onEdit, onDelete }: KnowledgeDetailProps) {
  return (
    <Modal
      open={record !== null}
      title={record?.title ?? ''}
      description={record ? `Record #${record.id}` : undefined}
      onClose={onClose}
      footer={
        record && (
          <>
            <button type="button" className="btn-secondary hover:text-red-600" onClick={() => onDelete(record)}>
              <Trash2 className="size-4" /> Delete
            </button>
            <button type="button" className="btn-primary" onClick={() => onEdit(record)}>
              <Pencil className="size-4" /> Edit
            </button>
          </>
        )
      }
    >
      {record && (
        <div className="space-y-6">
          <div className="flex flex-wrap gap-2">
            <Badge tone="brand">{record.technology}</Badge>
            <Badge>{record.module}</Badge>
          </div>
          <section>
            <h3 className="mb-2 text-xs font-semibold tracking-wider text-slate-500 uppercase">Problem</h3>
            <p className="text-sm leading-relaxed whitespace-pre-wrap text-slate-700">{record.problem}</p>
          </section>
          <section>
            <h3 className="mb-2 text-xs font-semibold tracking-wider text-slate-500 uppercase">Solution</h3>
            <p className="rounded-xl border border-line bg-slate-50 p-4 text-sm leading-relaxed whitespace-pre-wrap text-slate-800">{record.solution}</p>
          </section>
        </div>
      )}
    </Modal>
  )
}
