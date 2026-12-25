import { http } from './client'
import type { AskRequest, AskResponse } from '../types/api'

export async function ask(request: AskRequest, signal?: AbortSignal): Promise<AskResponse> {
  const { data } = await http.post<AskResponse>('/ask', request, { signal, timeout: 180_000 })
  return data
}
