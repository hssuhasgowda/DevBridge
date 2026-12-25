import { http } from './client'
import type { HealthResponse } from '../types/api'

export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const { data } = await http.get<HealthResponse>('/health', { signal, timeout: 5_000 })
  return data
}
