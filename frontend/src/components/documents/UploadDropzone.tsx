import { FileUp, UploadCloud } from 'lucide-react'
import { useRef, useState, type DragEvent, type KeyboardEvent } from 'react'
import { MAX_UPLOAD_BYTES } from '../../utils/validation'
import { formatBytes } from '../../utils/format'

export function UploadDropzone({ onFiles, disabled }: { onFiles: (files: File[]) => void; disabled?: boolean }) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  const open = () => !disabled && inputRef.current?.click()

  const onDrop = (event: DragEvent) => {
    event.preventDefault()
    setDragging(false)
    if (disabled) return
    const files = Array.from(event.dataTransfer.files)
    if (files.length > 0) onFiles(files)
  }

  const onKey = (event: KeyboardEvent) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      open()
    }
  }

  return (
    <div
      role="button"
      tabIndex={disabled ? -1 : 0}
      aria-disabled={disabled}
      aria-label="Upload PDF documents. Drop files here or press Enter to browse."
      onClick={open}
      onKeyDown={onKey}
      onDragOver={(e) => { e.preventDefault(); if (!disabled) setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      className={`group flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed px-6 py-12 text-center transition-all ${
        dragging ? 'border-brand-500 bg-brand-50' : 'border-slate-300 bg-white hover:border-brand-400 hover:bg-brand-50/40'
      } ${disabled ? 'cursor-not-allowed opacity-60' : ''}`}
    >
      <span className={`mb-4 flex size-14 items-center justify-center rounded-2xl ring-1 transition-colors ${dragging ? 'bg-brand-100 text-brand-700 ring-brand-200' : 'bg-brand-50 text-brand-600 ring-brand-100'}`}>
        {dragging ? <FileUp className="size-7" aria-hidden /> : <UploadCloud className="size-7" aria-hidden />}
      </span>
      <p className="text-base font-semibold text-slate-900">{dragging ? 'Drop to upload' : 'Drag and drop PDF files here'}</p>
      <p className="mt-1 text-sm text-slate-500">or <span className="font-medium text-brand-700 underline-offset-2 group-hover:underline">browse your computer</span></p>
      <p className="mt-4 text-xs text-slate-400">PDF only · up to {formatBytes(MAX_UPLOAD_BYTES)} by default · text-based PDFs (no OCR)</p>
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        className="hidden"
        onChange={(e) => {
          const files = Array.from(e.target.files ?? [])
          e.target.value = ''
          if (files.length > 0) onFiles(files)
        }}
      />
    </div>
  )
}
