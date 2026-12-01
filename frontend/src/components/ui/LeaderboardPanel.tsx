import { useMemo } from 'react'
import { useStore } from '../../data/store'
import type { BuildingEnergyComparison } from '../../types/api'
import { formatNumber } from '../../utils/format'
import { Empty, ErrorState, Loading } from './States'

/** Rows shown. Enough to read as a city-scale ranking, not a full table. */
const TOP_N = 10

interface LeaderboardPanelProps {
  /** Response already fetched by App for the 3D energy-intensity colouring. */
  data: BuildingEnergyComparison[] | null
  loading: boolean
  error: string | null
  onRetry: () => void
}

/**
 * Buildings ranked by energy intensity.
 *
 * Deliberately takes its data as props rather than calling the API: App
 * already requests /analytics/energy/by-building to colour the 3D city, so
 * reusing that response keeps this panel free of extra network traffic.
 *
 * Rows select through the existing `selectedBuildingId` store action, which
 * is the same state the 3D scene and the detail panels read — no second
 * selection mechanism.
 */
export default function LeaderboardPanel({
  data,
  loading,
  error,
  onRetry,
}: LeaderboardPanelProps) {
  const selectedBuildingId = useStore((s) => s.selectedBuildingId)
  const setSelectedBuildingId = useStore((s) => s.setSelectedBuildingId)

  const { ranked, rankable } = useMemo(() => {
    if (!data) return { ranked: [], rankable: 0 }
    // Only buildings with a known footprint can be ranked by intensity. The
    // rest are excluded rather than sorted as zero — a plain numeric subtract
    // would also yield NaN against null and scramble the whole order.
    const withIntensity = data.filter(
      (row): row is BuildingEnergyComparison & { intensity_w_per_m2: number } =>
        typeof row.intensity_w_per_m2 === 'number',
    )
    return {
      ranked: [...withIntensity]
        .sort((a, b) => b.intensity_w_per_m2 - a.intensity_w_per_m2)
        .slice(0, TOP_N),
      rankable: withIntensity.length,
    }
  }, [data])

  const total = data?.length ?? 0

  return (
    <div className="mt-6 space-y-3">
      <div>
        <h3 className="text-md font-semibold text-white">Energy intensity</h3>
        {/* Stated explicitly: intensity is per-m2, so the top row is the most
            intensive building, not necessarily the largest total consumer. */}
        <p className="text-[10px] text-slate-500 leading-relaxed">
          Top {TOP_N} by consumption per m² (W/m²). Normalised using original or estimated footprint areas,
          so this is not a ranking of total consumption.
        </p>
      </div>

      {loading && <Loading label="Ranking buildings…" />}

      {!loading && error && <ErrorState message={error} onRetry={onRetry} />}

      {!loading && !error && ranked.length === 0 && (
        <Empty message="No building energy data in this time range." />
      )}

      {!loading && !error && ranked.length > 0 && (
        <>
          <div className="bg-slate-700/30 rounded-lg border border-slate-600 divide-y divide-slate-700">
            {ranked.map((row, index) => {
              const isSelected = row.building_id === selectedBuildingId
              return (
                <button
                  key={row.building_id}
                  onClick={() =>
                    setSelectedBuildingId(isSelected ? null : row.building_id)
                  }
                  className={`w-full text-left px-3 py-2 transition-colors first:rounded-t-lg last:rounded-b-lg ${
                    isSelected ? 'bg-amber-500/15' : 'hover:bg-slate-700/50'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-mono text-slate-500 w-4 shrink-0">
                      {index + 1}
                    </span>
                    <span
                      className={`text-xs truncate flex-1 ${
                        isSelected ? 'text-amber-300' : 'text-slate-200'
                      }`}
                    >
                      {row.name}
                    </span>
                    <span className="text-xs font-mono text-slate-300 shrink-0">
                      {formatNumber(row.intensity_w_per_m2, 1)}
                      <span className="text-[10px] text-slate-500"> W/m²</span>
                    </span>
                  </div>
                  <div className="flex justify-between text-[10px] text-slate-500 mt-0.5 pl-6">
                    <span className="uppercase tracking-wide">
                      {row.building_type}
                    </span>
                    <span>
                      avg {formatNumber(row.average_consumption, 1)} kW · total{' '}
                      {formatNumber(row.total_consumption)} kW
                    </span>
                  </div>
                </button>
              )
            })}
          </div>

          {/* Says how much of the city this ranking can actually speak for.
              Without it, "top 10" reads as top 10 of 491 rather than of the
              136 buildings that have a footprint to normalise by. */}
          <p className="text-[10px] text-slate-500">
            Ranked across {rankable} of {total} buildings. Rankings use simulated energy readings and original or estimated building areas.
          </p>
        </>
      )}
    </div>
  )
}
