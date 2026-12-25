import { http } from './client'
import type { ConversationResponse } from '../types/api'

export async function getConversation(
  conversationId: string,
  projectId: number,
): Promise<ConversationResponse> {
  const { data } = await http.get<ConversationResponse>(`/conversations/${conversationId}`, {
    params: { project_id: projectId },
  })
  return data
}

export async function deleteConversation(conversationId: string, projectId: number): Promise<void> {
  await http.delete(`/conversations/${conversationId}`, { params: { project_id: projectId } })
}
