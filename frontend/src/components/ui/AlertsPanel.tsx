import { useApi } from '../../hooks/useApi'
import { getAlertsSummary } from '../../services/api'
import type { AlertSeverity } from '../../types/api'
import { formatDateTime } from '../../utils/format'
import { Empty, ErrorState, Loading } from './States'

const SEVERITY_COLORS: Record<AlertSeverity | string, string> = {
  critical: '#ef4444',
  high: '#f97316',
  medium: '#f59e0b',
  low: '#10b981',
}

export default function AlertsPanel() {
  const { data, loading, error, reload } = useApi(
    (signal) => getAlertsSummary(signal),
    [],
  )

  return (
    <div className="space-y-3">
      <h2 className="text-lg font-semibold text-white">Alerts</h2>

      {loading && <Loading label="Loading alerts…" />}
      {!loading && error && <ErrorState message={error} onRetry={reload} />}

      {!loading && !error && data && (
        <>
          <div className="grid grid-cols-3 gap-2">
            <div className="bg-slate-700/40 rounded-lg p-3 border border-slate-600">
              <div className="text-[10px] text-slate-400">Total</div>
              <div className="text-lg font-bold text-white">{data.total}</div>
            </div>
            <div className="bg-slate-700/40 rounded-lg p-3 border border-slate-600">
              <div className="text-[10px] text-slate-400">Open</div>
              <div className="text-lg font-bold text-amber-400">
                {data.open_count}
              </div>
            </div>
            <div className="bg-slate-700/40 rounded-lg p-3 border border-slate-600">
              <div className="text-[10px] text-slate-400">Resolved</div>
              <div className="text-lg font-bold text-emerald-400">
                {data.resolved_count}
              </div>
            </div>
          </div>

          {/* Severity breakdown, straight from the backend's by_severity map */}
          {Object.keys(data.by_severity).length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(data.by_severity).map(([severity, count]) => (
                <span
                  key={severity}
                  className="text-[10px] font-semibold px-2 py-0.5 rounded"
                  style={{
                    backgroundColor: `${SEVERITY_COLORS[severity] ?? '#64748b'}22`,
                    color: SEVERITY_COLORS[severity] ?? '#94a3b8',
                  }}
                >
                  {severity.toUpperCase()} {count}
                </span>
              ))}
            </div>
          )}

          <div className="text-[10px] text-slate-500">
            {data.building_specific_count} building-specific · {data.citywide_count}{' '}
            city-wide
          </div>

          {data.recent.length === 0 ? (
            <Empty message="No alerts in this time range." />
          ) : (
            <div className="space-y-2">
              {data.recent.map((alert) => (
                <div
                  key={alert.id}
                  className="bg-slate-700/30 rounded-lg p-3 border border-slate-600"
                >
                  <div className="flex items-start justify-between gap-2 mb-1">
                    <span
                      className="text-[10px] font-semibold px-1.5 py-0.5 rounded shrink-0"
                      style={{
                        backgroundColor: `${SEVERITY_COLORS[alert.severity] ?? '#64748b'}22`,
                        color: SEVERITY_COLORS[alert.severity] ?? '#94a3b8',
                      }}
                    >
                      {alert.severity.toUpperCase()}
                    </span>
                    <span
                      className={`text-[10px] shrink-0 ${
                        alert.is_resolved ? 'text-emerald-400' : 'text-amber-400'
                      }`}
                    >
                      {alert.is_resolved ? 'resolved' : 'open'}
                    </span>
                  </div>
                  <p className="text-xs text-slate-300 leading-snug">
                    {alert.message}
                  </p>
                  <div className="text-[10px] text-slate-500 mt-1.5">
                    {alert.alert_type} ·{' '}
                    {alert.building_id ? `building ${alert.building_id}` : 'city-wide'}{' '}
                    · {formatDateTime(alert.created_at)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}
