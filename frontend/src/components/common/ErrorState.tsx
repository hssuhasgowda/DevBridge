import { RefreshCw, ServerCrash } from 'lucide-react'
import type { ApiError } from '../../api/client'

interface ErrorStateProps {
  error: ApiError
  onRetry?: () => void
  title?: string
}

export function ErrorState({ error, onRetry, title }: ErrorStateProps) {
  return (
    <div role="alert" className="card flex flex-col items-center border-red-200 bg-red-50/40 px-6 py-10 text-center">
      <span className="mb-3 flex size-11 items-center justify-center rounded-2xl bg-red-100 text-red-600">
        <ServerCrash className="size-5" aria-hidden />
      </span>
      <h3 className="text-base font-semibold">{title ?? (error.isNetwork ? 'Backend unreachable' : 'Something went wrong')}</h3>
      <p className="mt-1 max-w-md text-sm text-slate-600">{error.message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn-secondary mt-4">
          <RefreshCw className="size-4" /> Try again
        </button>
      )}
    </div>
  )
}

export function InlineError({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
      {message}
    </p>
  )
}
