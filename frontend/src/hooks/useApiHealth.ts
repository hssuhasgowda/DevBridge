import { useEffect, useState } from 'react'
import { getHealth } from '../api/healthApi'

export type ApiStatus = 'checking' | 'online' | 'offline'

/** Polls GET /health so the top bar can show backend connectivity. */
export function useApiHealth(intervalMs = 20_000): ApiStatus {
  const [status, setStatus] = useState<ApiStatus>('checking')

  useEffect(() => {
    let active = true
    const check = () => {
      getHealth().then(
        () => active && setStatus('online'),
        () => active && setStatus('offline'),
      )
    }
    check()
    const timer = window.setInterval(check, intervalMs)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [intervalMs])

  return status
}
