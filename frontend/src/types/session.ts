import type { AskResponse, Citation, DocumentIngestionResponse } from './api'

export interface SessionConversation {
  id: string
  projectId: number
  title: string
  createdAt: number
  updatedAt: number
}

export interface UploadRecord {
  id: string
  fileName: string
  fileSize: number
  uploadedAt: number
  result: DocumentIngestionResponse
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'error'
  content: string
  createdAt: number
  /** Full /ask response for answers produced in this browser session. */
  response?: AskResponse
  /** Citations restored from a stored conversation (no excerpt available). */
  restoredCitations?: Pick<
    Citation,
    'source_id' | 'document_id' | 'document_version' | 'document_name' | 'page_start' | 'page_end'
  >[]
  /** Status restored from stored message details. */
  restoredStatus?: string
  /** For error messages: the question to resend. */
  retryQuestion?: string
}

export interface ChatState {
  conversationId: string | null
  projectId: number | null
  messages: ChatMessage[]
  /** True while a /ask request is in flight (survives page navigation). */
  pending: boolean
}
