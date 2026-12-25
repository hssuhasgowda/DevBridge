import { http } from './client'
import type { SearchRequest, SearchResponse } from '../types/api'

export async function search(request: SearchRequest, signal?: AbortSignal): Promise<SearchResponse> {
  const { data } = await http.post<SearchResponse>('/search', request, { signal })
  return data
}
