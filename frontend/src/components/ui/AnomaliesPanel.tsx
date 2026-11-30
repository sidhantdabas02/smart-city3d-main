import { useApi } from '../../hooks/useApi'
import { getEnergyAnomalies } from '../../services/api'
import { formatDateTime, formatNumber } from '../../utils/format'
import { Empty, ErrorState, Loading } from './States'

/**
 * Replaces the old "AI Recommendations" panel.
 *
 * The previous version invented savings figures and optimisation advice. This
 * shows only what the backend's anomaly detector actually reports: the reading
 * observed, what was expected for that building at that hour, and how far
 * apart they are. Nothing is extrapolated into a recommendation.
 */
export default function AnomaliesPanel() {
  const { data, loading, error, reload } = useApi(
    (signal) => getEnergyAnomalies(signal),
    [],
  )

  return (
    <div className="space-y-3">
      <div>
        <h2 className="text-lg font-semibold text-white">Energy anomalies</h2>
        <p className="text-[10px] text-slate-500">
          Readings unusual for that building at that hour
        </p>
      </div>

      {loading && <Loading label="Detecting anomalies…" />}
      {!loading && error && <ErrorState message={error} onRetry={reload} />}

      {!loading && !error && data && (
        <>
          <div className="text-[10px] text-slate-500">
            {data.anomaly_count} flagged of{' '}
            {formatNumber(data.readings_evaluated)} readings (
            {data.anomaly_rate_pct}%) · z &gt; {data.z_threshold}
          </div>

          {data.anomalies.length === 0 ? (
            <Empty message="No anomalies detected in this time range." />
          ) : (
            <div className="space-y-2">
              {data.anomalies.map((a) => {
                const above = a.direction === 'above'
                const color = above ? '#ef4444' : '#38bdf8'
                return (
                  <div
                    key={`${a.building_id}-${a.timestamp}`}
                    className="bg-slate-700/30 rounded-lg p-3 border border-slate-600"
                  >
                    <div className="flex items-start justify-between gap-2 mb-1">
                      <span className="text-xs font-semibold text-white truncate">
                        {a.building_name}
                      </span>
                      <span
                        className="text-[10px] font-mono shrink-0"
                        style={{ color }}
                      >
                        z {a.z_score > 0 ? '+' : ''}
                        {a.z_score.toFixed(1)}
                      </span>
                    </div>

                    <div className="flex items-baseline gap-2 text-xs">
                      <span style={{ color }} className="font-semibold">
                        {formatNumber(a.observed_value, 1)} kW
                      </span>
                      <span className="text-slate-500">
                        expected {formatNumber(a.expected_value, 1)} kW
                      </span>
                    </div>

                    <div className="text-[10px] text-slate-500 mt-1.5">
                      {a.building_type} · {formatDateTime(a.timestamp)} ·{' '}
                      {above ? 'above' : 'below'} normal
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </>
      )}
    </div>
  )
}
