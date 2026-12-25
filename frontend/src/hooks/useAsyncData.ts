import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, toApiError } from '../api/client'

export interface AsyncState<T> {
  data: T | null
  error: ApiError | null
  loading: boolean
  reload: () => void
  setData: (value: T | null | ((current: T | null) => T | null)) => void
}

/** Runs a loader on mount (and on reload), cancelling stale requests. */
export function useAsyncData<T>(loader: (signal: AbortSignal) => Promise<T>): AsyncState<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)
  const loaderRef = useRef(loader)

  useEffect(() => {
    loaderRef.current = loader
  })

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    loaderRef.current(controller.signal).then(
      (result) => {
        if (!active) return
        setData(result)
        setError(null)
        setLoading(false)
      },
      (failure: unknown) => {
        if (!active) return
        const apiError = toApiError(failure)
        if (apiError.code === 'cancelled') return
        setError(apiError)
        setLoading(false)
      },
    )
    return () => {
      active = false
      controller.abort()
    }
  }, [tick])

  const reload = useCallback(() => {
    setLoading(true)
    setError(null)
    setTick((t) => t + 1)
  }, [])

  return { data, error, loading, reload, setData }
}
