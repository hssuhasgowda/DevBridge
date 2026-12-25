import { http } from './client'
import type { DocumentIngestionResponse } from '../types/api'

export async function uploadDocument(
  file: File,
  options: {
    documentId?: number
    onProgress?: (percent: number) => void
    signal?: AbortSignal
  } = {},
): Promise<DocumentIngestionResponse> {
  const form = new FormData()
  form.append('file', file)
  if (options.documentId !== undefined) form.append('document_id', String(options.documentId))
  const { data } = await http.post<DocumentIngestionResponse>('/documents', form, {
    signal: options.signal,
    // Embedding a large PDF on CPU can take minutes.
    timeout: 600_000,
    onUploadProgress: (event) => {
      if (options.onProgress && event.total) {
        options.onProgress(Math.round((event.loaded / event.total) * 100))
      }
    },
  })
  return data
}

export async function reconcileDocument(documentId: number): Promise<DocumentIngestionResponse> {
  const { data } = await http.post<DocumentIngestionResponse>(
    `/documents/${documentId}/reconcile`,
    undefined,
    { timeout: 600_000 },
  )
  return data
}
