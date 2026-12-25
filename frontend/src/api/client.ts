import axios, { AxiosError } from 'axios'

// Development: requests go to /api and the Vite proxy forwards them to the
// backend (it has no CORS middleware). Production builds set VITE_API_BASE_URL.
const baseURL = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api'

export const http = axios.create({ baseURL, timeout: 120_000 })

export class ApiError extends Error {
  readonly status: number | null
  readonly code: string | null
  readonly fieldErrors: Record<string, string>

  constructor(
    message: string,
    status: number | null,
    code: string | null = null,
    fieldErrors: Record<string, string> = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.fieldErrors = fieldErrors
  }

  get isNetwork(): boolean {
    return this.status === null
  }
}

interface ValidationItem {
  loc?: (string | number)[]
  msg?: string
}

function parseDetail(detail: unknown): {
  message?: string
  code?: string
  fields: Record<string, string>
} {
  if (typeof detail === 'string') return { message: detail, fields: {} }
  if (Array.isArray(detail)) {
    const fields: Record<string, string> = {}
    for (const item of detail as ValidationItem[]) {
      const field = item.loc?.filter((p) => p !== 'body' && p !== 'query' && p !== 'path').join('.')
      if (field && item.msg && !(field in fields)) fields[field] = item.msg
    }
    const first = Object.entries(fields)[0]
    return {
      message: first ? `${first[0]}: ${first[1]}` : 'The request was not valid.',
      fields,
    }
  }
  if (detail && typeof detail === 'object') {
    const d = detail as { code?: string; message?: string }
    return { message: d.message, code: d.code, fields: {} }
  }
  return { fields: {} }
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error
  if (axios.isCancel(error)) return new ApiError('The request was cancelled.', null, 'cancelled')
  if (error instanceof AxiosError) {
    if (!error.response) {
      return new ApiError(
        'Cannot reach the DevBridge backend. Check that the API server is running.',
        null,
        'network_error',
      )
    }
    const { status, data } = error.response as { status: number; data: { detail?: unknown } | undefined }
    const parsed = parseDetail(data?.detail)
    return new ApiError(
      parsed.message ?? `The server returned an unexpected error (HTTP ${status}).`,
      status,
      parsed.code ?? null,
      parsed.fields,
    )
  }
  return new ApiError(error instanceof Error ? error.message : 'Something went wrong.', null)
}

http.interceptors.response.use(
  (response) => response,
  (error: unknown) => Promise.reject(toApiError(error)),
)
