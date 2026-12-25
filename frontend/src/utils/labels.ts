const DEGRADED: Record<string, string> = {
  dense_unavailable: 'Semantic (dense) retrieval was unavailable; results use keyword matching only.',
  rerank_timeout: 'Reranking timed out; results are in fusion order.',
  rerank_unavailable: 'Reranking was unavailable; results are in fusion order.',
  answer_truncated: 'The answer was cut off by the output token limit.',
  invalid_citations_removed: 'Citations that did not match any retrieved source were removed.',
  unsupported_numbers: 'The answer contains numbers that do not appear in the cited evidence.',
  uncited_statements: 'Some statements in the answer carry no citation.',
  summary_unavailable: 'The rolling conversation summary could not be updated.',
  token_preflight_unavailable: 'Token counting was unavailable; a local estimate was used.',
}

export function describeDegraded(code: string): string {
  return DEGRADED[code] ?? code.replace(/_/g, ' ')
}

const REASONS: Record<string, string> = {
  no_relevant_evidence: 'No retrieved passage was relevant enough to answer this question.',
  model_declined: 'The model reported that the evidence does not answer the question.',
  unsupported_identifier: 'The draft answer mentioned an identifier that is not in the evidence, so it was withheld.',
  uncited_answer: 'The draft answer did not cite any retrieved source, so it was withheld.',
}

export function describeReason(code: string | null): string | null {
  if (!code) return null
  return REASONS[code] ?? code.replace(/_/g, ' ')
}

export const SOURCE_LABELS: Record<string, string> = {
  dense: 'Semantic',
  sparse: 'Keyword',
  exact: 'Exact ID',
}

export function sourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source
}
