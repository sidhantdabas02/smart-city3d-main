import { useCallback, useState } from 'react'
import { useStore } from '../../data/store'
import { useApi } from '../../hooks/useApi'
import { getMlModels, postEnergyForecast } from '../../services/api'
import type { ForecastResponse, ModelInfo } from '../../types/api'
import { formatDateTime, formatNumber } from '../../utils/format'
import { Empty, ErrorState, Loading } from './States'

/** Energy model identifier, as reported by GET /ml/models. */
const ENERGY_MODEL = 'energy_forecaster'

const HORIZON_OPTIONS = [1, 6, 12, 24]
const DEFAULT_HORIZON = 6

/**
 * Energy forecast for the currently selected building, plus the status of the
 * model that produces it.
 *
 * Lives in the left column beside the building's historical metrics so a
 * forecast is read next to the actuals it extends, and so the right-hand
 * analytics column does not grow.
 */
export default function ForecastPanel() {
  const selectedBuildingId = useStore((s) => s.selectedBuildingId)
  const [horizon, setHorizon] = useState(DEFAULT_HORIZON)

  // Refetches when either the building or the horizon changes; useApi aborts
  // the in-flight request so a slow reply cannot overwrite a newer one.
  const forecast = useApi(
    useCallback(
      (signal: AbortSignal) =>
        selectedBuildingId === null
          ? Promise.resolve(null)
          : postEnergyForecast(selectedBuildingId, horizon, signal),
      [selectedBuildingId, horizon],
    ),
    [selectedBuildingId, horizon],
  )

  const models = useApi((signal) => getMlModels(signal), [])
  const energyModel =
    models.data?.find((m) => m.model_name === ENERGY_MODEL) ?? null

  return (
    <div className="mt-6 space-y-3">
      <div>
        <h3 className="text-md font-semibold text-white">Energy forecast</h3>
        <p className="text-[10px] text-slate-500">
          Predicted consumption after the latest reading
        </p>
      </div>

      <ModelStatus
        model={energyModel}
        loading={models.loading}
        error={models.error}
        hasModels={!!models.data}
      />

      {selectedBuildingId === null ? (
        <Empty message="Select a building to view its forecast" />
      ) : (
        <div className="bg-slate-700/30 rounded-lg p-4 border border-slate-600 space-y-3">
          {/* Horizon selector */}
          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-400">Next</span>
            <div className="flex gap-1">
              {HORIZON_OPTIONS.map((h) => (
                <button
                  key={h}
                  onClick={() => setHorizon(h)}
                  className={`px-2 py-1 rounded text-[11px] transition-colors ${
                    horizon === h
                      ? 'bg-sky-600 text-white'
                      : 'bg-slate-700 text-slate-300 hover:bg-slate-600'
                  }`}
                >
                  {h}h
                </button>
              ))}
            </div>
          </div>

          {forecast.loading && <Loading label="Running model…" />}

          {!forecast.loading && forecast.error && (
            <ErrorState message={forecast.error} onRetry={forecast.reload} />
          )}

          {!forecast.loading && !forecast.error && forecast.data && (
            <ForecastResult data={forecast.data} />
          )}
        </div>
      )}
    </div>
  )
}

/**
 * Forecast rows.
 *
 * Each row carries a dashed left border and a distinct colour so predicted
 * values are never mistaken for the historical metrics shown directly above
 * in this column.
 */
function ForecastResult({ data }: { data: ForecastResponse }) {
  if (data.points.length === 0) {
    return <Empty message="The model returned no forecast points." />
  }

  return (
    <>
      <div className="space-y-1">
        {data.points.map((point) => (
          <div
            key={point.target_timestamp}
            className="flex items-center justify-between py-1.5 pl-2 border-l-2 border-dashed border-sky-500/60"
          >
            <span className="text-xs text-slate-400">
              {formatDateTime(point.target_timestamp)}
            </span>
            <span className="text-sm font-mono text-sky-300">
              {formatNumber(point.predicted_value, 1)}{' '}
              <span className="text-[10px] text-slate-500">{data.unit}</span>
            </span>
          </div>
        ))}
      </div>

      <div className="text-[10px] text-slate-500 pt-2 border-t border-slate-700 space-y-1">
        <p>
          Forecast from {formatDateTime(data.origin)} · {data.model_version}
        </p>
        {/* Backend caveat about uncalibrated point predictions. */}
        <p className="leading-relaxed">{data.note}</p>
      </div>
    </>
  )
}

/**
 * Compact status line for the model behind the forecast.
 *
 * When no artifact is trained the API returns an empty list here and 503 on
 * the forecast call; both are surfaced as-is rather than hidden, so an
 * untrained backend is obvious instead of silently producing nothing.
 */
function ModelStatus({
  model,
  loading,
  error,
  hasModels,
}: {
  model: ModelInfo | null
  loading: boolean
  error: string | null
  hasModels: boolean
}) {
  if (loading) {
    return <p className="text-[10px] text-slate-500">Checking model status…</p>
  }

  if (error) {
    return (
      <p className="text-[10px] text-amber-400/80">
        Model status unavailable: {error}
      </p>
    )
  }

  if (!model) {
    return (
      <div className="text-[10px] text-amber-400/80 bg-amber-950/30 border border-amber-800/40 rounded p-2 leading-relaxed">
        {hasModels
          ? 'No trained energy model on the backend. Forecasting is unavailable until the model is trained.'
          : 'Model registry returned nothing.'}
      </div>
    )
  }

  const metrics = model.test_metrics

  return (
    <div className="bg-slate-700/20 border border-slate-700 rounded p-2 space-y-1">
      <div className="flex items-center justify-between">
        <span className="text-[11px] text-slate-300">{model.version_tag}</span>
        <span className="flex items-center gap-1 text-[10px] text-emerald-400">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
          trained
        </span>
      </div>
      <div className="text-[10px] text-slate-500">
        {model.selected_estimator}
      </div>
      {metrics && (
        <div className="flex gap-3 text-[10px] font-mono text-slate-400">
          <span>MAE {formatNumber(metrics.mae, 2)}</span>
          <span>RMSE {formatNumber(metrics.rmse, 2)}</span>
          <span>R² {metrics.r2.toFixed(3)}</span>
        </div>
      )}
    </div>
  )
}
