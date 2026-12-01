import { useCallback, useEffect, useState } from 'react'

export interface ApiState<T> {
  data: T | null
  loading: boolean
  error: string | null
  reload: () => void
}

/**
 * Runs one API call and tracks loading/error state.
 *
 * Requests are aborted when the inputs change or the component unmounts, so a
 * slow response for a previously-selected building can never overwrite the
 * current one. Each section of the dashboard uses its own instance, which is
 * why one failing endpoint does not blank the whole page.
 */
export function useApi<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  deps: React.DependencyList = [],
): ApiState<T> {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [nonce, setNonce] = useState(0)

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fetcher, deps)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setLoading(true)
    setError(null)

    run(controller.signal)
      .then((result) => {
        if (active) {
          setData(result)
          setError(null)
        }
      })
      .catch((err: unknown) => {
        // Aborts are intentional; do not surface them as failures.
        if (err instanceof DOMException && err.name === 'AbortError') return
        if (active) {
          setData(null)
          setError(err instanceof Error ? err.message : 'Unexpected error')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [run, nonce])

  const reload = useCallback(() => setNonce((n) => n + 1), [])

  return { data, loading, error, reload }
}
