// Types mirror the backend Pydantic schemas (backend/app/schemas/*).

export interface HealthResponse {
  status: string
  application: string
}

// knowledge_schema.py
export interface KnowledgeInput {
  title: string
  technology: string
  module: string
  problem: string
  solution: string
}

export interface KnowledgeRecord extends KnowledgeInput {
  id: number
}

// document_schema.py
export type UploadDecision =
  | 'new_document'
  | 'new_version'
  | 'unchanged_file'
  | 'unchanged_content'

export interface DocumentIngestionResponse {
  document_id: number
  version_number: number | null
  status: 'completed' | 'unchanged' | string
  decision: UploadDecision | null
  chunk_count: number
  embedded: number
  reused: number
  deleted: number
}

// search_schema.py
export interface SearchRequest {
  query: string
  project_id?: number
  document_ids?: number[]
  limit?: number
  rerank: boolean
}

export interface SearchHit {
  chunk_id: string
  document_id: number
  document_version: number
  project_id: number
  document_name: string
  page_start: number
  page_end: number
  heading: string | null
  text: string
  dense_rank: number | null
  sparse_rank: number | null
  exact_rank: number | null
  fusion_score: number
  fusion_rank: number
  reranker_score: number | null
  retrieval_sources: string[]
  matched_identifiers: string[]
  identifier_source: string | null
}

export interface SearchResponse {
  query: string
  query_kind: string
  project_id: number
  identifiers: string[]
  queries_used: string[]
  reranked: boolean
  degraded: string[]
  timings_ms: Record<string, number>
  results: SearchHit[]
}

// ask_schema.py
export interface AskRequest {
  question: string
  project_id?: number
  document_ids?: number[]
  conversation_id?: string
  rerank: boolean
  max_output_tokens?: number
}

export interface Citation {
  source_id: string
  document_id: number
  document_version: number
  chunk_id: string
  project_id: number
  document_name: string
  page_start: number
  page_end: number
  heading: string | null
  excerpt: string
  retrieval_sources: string[]
  matched_identifiers: string[]
  fusion_rank: number
  reranker_score: number | null
}

export type AnswerStatus = 'answered' | 'insufficient_evidence'

export interface AskRetrievalInfo {
  query_kind?: string
  queries_used?: string[]
  identifiers?: string[]
  hits_retrieved?: number
  evidence_used?: number
  evidence_omitted?: number
  reranked?: boolean
  timings_ms?: Record<string, number>
  degraded?: string[]
}

export interface AskGenerationInfo {
  called_model?: boolean
  model?: string
  prompt_version?: string
  latency_ms?: number
  stop_reason?: string | null
  provider_input_tokens?: number | null
  provider_output_tokens?: number | null
  history_messages_included?: number
  history_messages_dropped?: number
  summary_included?: boolean
  invalid_citations_removed?: string[]
  unsupported_numbers?: string[]
  uncited_statements?: number
  [key: string]: unknown
}

export interface AskResponse {
  conversation_id: string
  project_id: number
  status: AnswerStatus
  reason: string | null
  answer: string
  citations: Citation[]
  related_sources: Citation[]
  retrieval: AskRetrievalInfo
  generation: AskGenerationInfo
  degraded: string[]
}

export interface ConversationMessage {
  sequence: number
  role: 'user' | 'assistant'
  content: string
  details: Record<string, unknown> | null
  created_at: string
}

export interface ConversationResponse {
  conversation_id: string
  project_id: number
  summary: string | null
  messages: ConversationMessage[]
}
