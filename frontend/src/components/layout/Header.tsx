interface HeaderProps {
  /** Analytics window actually returned by the backend, if loaded. */
  rangeLabel?: string | null
  buildingCount?: number | null
}

export default function Header({ rangeLabel, buildingCount }: HeaderProps) {
  return (
    <header className="bg-slate-800/80 backdrop-blur-sm border-b border-slate-700 px-6 py-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-gradient-to-br from-blue-500 to-purple-600 flex items-center justify-center">
            <svg
              className="w-6 h-6 text-white"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4"
              />
            </svg>
          </div>
          <div>
            <h1 className="text-xl font-bold text-white tracking-tight">
              Smart City Operations Center
            </h1>
            <p className="text-xs text-slate-400">
              Urban infrastructure analytics
            </p>
          </div>
        </div>

        {/*
          The old header showed a green "Live" pulse and a clock rendered once
          at mount. Neither was true: the backend serves historical readings,
          and the clock never ticked. It now states the data mode and the real
          analytics window.
        */}
        <div className="flex items-center gap-4 text-sm">
          {buildingCount != null && (
            <span className="text-slate-400">{buildingCount} buildings</span>
          )}
          <span className="px-2 py-1 rounded bg-slate-700/60 text-slate-300 text-xs">
            Data: Historical
          </span>
          {rangeLabel && (
            <span className="text-xs text-slate-500 hidden lg:inline">
              {rangeLabel}
            </span>
          )}
        </div>
      </div>
    </header>
  )
}
