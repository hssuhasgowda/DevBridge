import { Layers, Pencil, Trash2 } from 'lucide-react'
import type { KnowledgeRecord } from '../../types/api'
import { truncate } from '../../utils/format'
import { Badge } from '../common/Badge'

interface KnowledgeCardProps {
  record: KnowledgeRecord
  onOpen: () => void
  onEdit: () => void
  onDelete: () => void
}

export function KnowledgeCard({ record, onOpen, onEdit, onDelete }: KnowledgeCardProps) {
  return (
    <article className="card card-hover group flex flex-col p-5">
      <div className="mb-3 flex flex-wrap items-center gap-1.5">
        <Badge tone="brand">{record.technology}</Badge>
        <Badge><Layers className="size-3" aria-hidden />{record.module}</Badge>
        <span className="ml-auto font-mono text-xs text-slate-400">#{record.id}</span>
      </div>
      <h3 className="text-[15px] leading-snug font-semibold">
        <button type="button" onClick={onOpen} className="text-left hover:text-brand-700 focus-visible:underline">
          {record.title}
        </button>
      </h3>
      <p className="mt-2 flex-1 text-sm leading-relaxed text-slate-600">{truncate(record.problem, 160)}</p>
      <div className="mt-4 flex items-center justify-between border-t border-line pt-3">
        <button type="button" onClick={onOpen} className="text-sm font-medium text-brand-700 hover:underline">View details</button>
        <div className="flex gap-1">
          <button type="button" onClick={onEdit} className="btn-icon btn-ghost p-1.5" aria-label={`Edit ${record.title}`} title="Edit">
            <Pencil className="size-4" />
          </button>
          <button type="button" onClick={onDelete} className="btn-icon btn-ghost p-1.5 hover:bg-red-50 hover:text-red-600" aria-label={`Delete ${record.title}`} title="Delete">
            <Trash2 className="size-4" />
          </button>
        </div>
      </div>
    </article>
  )
}
