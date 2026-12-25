import { http } from './client'
import type { KnowledgeInput, KnowledgeRecord } from '../types/api'

export async function listKnowledge(signal?: AbortSignal): Promise<KnowledgeRecord[]> {
  const { data } = await http.get<KnowledgeRecord[]>('/knowledge', { signal })
  return data
}

export async function getKnowledge(id: number): Promise<KnowledgeRecord> {
  const { data } = await http.get<KnowledgeRecord>(`/knowledge/${id}`)
  return data
}

export async function createKnowledge(input: KnowledgeInput): Promise<KnowledgeRecord> {
  const { data } = await http.post<KnowledgeRecord>('/knowledge', input)
  return data
}

export async function updateKnowledge(id: number, input: KnowledgeInput): Promise<KnowledgeRecord> {
  const { data } = await http.put<KnowledgeRecord>(`/knowledge/${id}`, input)
  return data
}

export async function deleteKnowledge(id: number): Promise<void> {
  await http.delete(`/knowledge/${id}`)
}
