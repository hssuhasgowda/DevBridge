import type { KnowledgeInput } from '../types/api'

// Limits copied from backend/app/schemas/knowledge_schema.py.
export const KNOWLEDGE_LIMITS = {
  title: { min: 5, max: 150 },
  technology: { min: 2, max: 50 },
  module: { min: 2, max: 100 },
  problem: { min: 10 },
  solution: { min: 10 },
} as const

export type KnowledgeErrors = Partial<Record<keyof KnowledgeInput, string>>

export function validateKnowledge(values: KnowledgeInput): KnowledgeErrors {
  const errors: KnowledgeErrors = {}
  for (const key of Object.keys(KNOWLEDGE_LIMITS) as (keyof KnowledgeInput)[]) {
    const limit = KNOWLEDGE_LIMITS[key]
    const length = values[key].trim().length
    if (length < limit.min) errors[key] = `Enter at least ${limit.min} characters.`
    else if ('max' in limit && length > limit.max) errors[key] = `Keep this under ${limit.max} characters.`
  }
  return errors
}

export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024 // backend INGEST_MAX_FILE_BYTES default
export const ASK_MAX_QUESTION_CHARS = 2000 // backend ASK_MAX_QUESTION_CHARS default
export const SEARCH_MAX_QUERY_CHARS = 500 // search_schema.MAX_QUERY_CHARS

export function validatePdf(file: File): string | null {
  const looksLikePdf = file.name.toLowerCase().endsWith('.pdf') || file.type === 'application/pdf'
  if (!looksLikePdf) return 'Only PDF files are supported.'
  if (file.size === 0) return 'This file is empty.'
  if (file.size > MAX_UPLOAD_BYTES) return 'This file is larger than the 20 MB default limit.'
  return null
}
