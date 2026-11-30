/**
 * Shared loading / error / empty states.
 *
 * Defined once so every API-driven panel behaves the same way, and so no
 * panel ever renders a placeholder number that could be mistaken for data.
 */

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-400 py-4">
      <span className="w-3 h-3 rounded-full border-2 border-slate-500 border-t-transparent animate-spin" />
      {label}
    </div>
  )
}

/** Grey pulsing blocks used while KPI tiles load, so no fake value is shown. */
export function SkeletonCards({ count = 4 }: { count?: number }) {
  return (
    <div className="grid grid-cols-2 gap-3">
      {Array.from({ length: count }).map((_, i) => (
        <div
          key={i}
          className="bg-slate-700/40 rounded-lg p-4 border border-slate-600 animate-pulse"
        >
          <div className="h-3 w-16 bg-slate-600/70 rounded mb-3" />
          <div className="h-6 w-20 bg-slate-600/70 rounded" />
        </div>
      ))}
    </div>
  )
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  return (
    <div className="bg-red-950/40 border border-red-800/60 rounded-lg p-3 text-sm">
      <p className="text-red-300 font-medium mb-1">Couldn’t load data</p>
      <p className="text-red-200/70 text-xs break-words">{message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-2 text-xs px-2 py-1 rounded bg-red-800/50 hover:bg-red-800/80 text-red-100 transition-colors"
        >
          Retry
        </button>
      )}
    </div>
  )
}

export function Empty({ message }: { message: string }) {
  return (
    <div className="p-4 bg-slate-700/30 rounded-lg border border-slate-600 text-center">
      <p className="text-slate-400 text-sm">{message}</p>
    </div>
  )
}
