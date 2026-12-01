import { useCallback } from 'react'
import { useStore } from '../../data/store'
import { useApi } from '../../hooks/useApi'
import {
  getBuildingAirQualityKpis,
  getBuildingEnergyKpis,
  getBuildingTrafficKpis,
} from '../../services/api'
import type { Building, DashboardResponse } from '../../types/api'
import { formatDateTime, formatNumber } from '../../utils/format'
import { Empty, ErrorState, Loading, SkeletonCards } from './States'

interface StatsPanelProps {
  dashboard: DashboardResponse | null
  loading: boolean
  error: string | null
  onRetry: () => void
  buildings: Building[]
}

function StatCard({
  label,
  value,
  unit,
  color,
  icon,
}: {
  label: string
  value: string
  unit?: string
  color: string
  icon: string
}) {
  return (
    <div className="bg-slate-700/50 rounded-lg p-4 border border-slate-600">
      <div className="flex items-center justify-between mb-2">
        <span className="text-slate-400 text-sm">{label}</span>
        <span className="text-xl">{icon}</span>
      </div>
      <div className="text-2xl font-bold leading-tight" style={{ color }}>
        {value}
      </div>
      {unit && <div className="text-[10px] text-slate-500 mt-0.5">{unit}</div>}
    </div>
  )
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between py-2 border-b border-slate-700 last:border-0">
      <span className="text-slate-400 text-sm">{label}</span>
      <span className="text-sm font-mono text-slate-200">{value}</span>
    </div>
  )
}

/** Per-building metrics, fetched only when a building is selected. */
function SelectedBuildingDetails({ building }: { building: Building }) {
  const id = building.id

  // Three separate calls keyed on the building id. useApi aborts the previous
  // request when the id changes, so a slow response for the last building
  // cannot overwrite the current one, and re-selecting the same building does
  // not refetch (the dependency is unchanged).
  const energy = useApi(
    useCallback((signal: AbortSignal) => getBuildingEnergyKpis(id, signal), [id]),
    [id],
  )
  const traffic = useApi(
    useCallback((signal: AbortSignal) => getBuildingTrafficKpis(id, signal), [id]),
    [id],
  )
  const air = useApi(
    useCallback(
      (signal: AbortSignal) => getBuildingAirQualityKpis(id, signal),
      [id],
    ),
    [id],
  )

  const loading = energy.loading || traffic.loading || air.loading
  const error = energy.error ?? traffic.error ?? air.error

  return (
    <div className="mt-6">
      <h3 className="text-md font-semibold text-white mb-3 flex items-center gap-2">
        <span className="w-2 h-2 rounded-full bg-yellow-500 shrink-0" />
        {building.name}
      </h3>

      <div className="bg-slate-700/30 rounded-lg p-4 border border-slate-600">
        <div className="text-sm text-slate-400">Type: {building.building_type}</div>
        {/*
          OpenStreetMap does not know most of these. Missing values render as
          "Unknown", never as 0 or a guess — only 23 of 491 buildings record
          floors and 136 have a traced footprint. The 3D scene does apply a
          fallback HEIGHT for unknown floors, but that is presentation only and
          is deliberately not surfaced here as if it were data.
        */}
        <div className="text-xs text-slate-500 mt-1">
          {building.address ?? 'No address in OpenStreetMap'}
        </div>
        <div className="text-xs text-slate-500 mt-1">
          {building.floors != null
            ? `${building.floors} floors${building.floors_are_estimated === true ? " (estimated)" : building.floors_are_estimated === false ? " (OSM)" : " (source unverified)"}`
            : 'Floors unknown'}{' '}
          ·{' '}
          {building.area != null
            ? `${formatNumber(building.area)} m² footprint${building.area_is_estimated === true ? " (estimated)" : building.area_is_estimated === false ? " (OSM)" : " (source unverified)"}`
            : 'Footprint unknown'}
        </div>

        {loading && <Loading label="Loading building metrics…" />}

        {!loading && error && (
          <div className="mt-3">
            <ErrorState
              message={error}
              onRetry={() => {
                energy.reload()
                traffic.reload()
                air.reload()
              }}
            />
          </div>
        )}

        {!loading && !error && (
          <div className="space-y-1 mt-4">
            {energy.data && (
              <>
                <Metric
                  label="Avg energy"
                  value={`${formatNumber(energy.data.average_consumption, 1)} kW`}
                />
                <Metric
                  label="Peak energy"
                  value={`${formatNumber(energy.data.peak_consumption, 1)} kW`}
                />
              </>
            )}
            {traffic.data && (
              <>
                <Metric
                  label="Total vehicles"
                  value={formatNumber(traffic.data.total_vehicles)}
                />
                <Metric
                  label="Avg speed"
                  value={`${formatNumber(traffic.data.average_speed, 1)} km/h`}
                />
                <Metric
                  label="Latest congestion"
                  value={traffic.data.latest_congestion ?? '—'}
                />
              </>
            )}
            {air.data && (
              <>
                <Metric label="Avg AQI" value={formatNumber(air.data.average_aqi, 1)} />
                <Metric
                  label="PM2.5"
                  value={`${formatNumber(air.data.average_pm2_5, 1)} µg/m³`}
                />
              </>
            )}
            {energy.data?.reading_count === 0 && (
              <p className="text-xs text-slate-500 pt-2">
                No readings for this building in the selected range.
              </p>
            )}
          </div>
        )}

        <div className="mt-4 text-xs text-slate-500">Building ID: {building.id}</div>
      </div>
    </div>
  )
}

export default function StatsPanel({
  dashboard,
  loading,
  error,
  onRetry,
  buildings,
}: StatsPanelProps) {
  const selectedBuildingId = useStore((s) => s.selectedBuildingId)
  const selected = buildings.find((b) => b.id === selectedBuildingId) ?? null

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold text-white">City Overview</h2>

      {loading && <SkeletonCards />}

      {!loading && error && <ErrorState message={error} onRetry={onRetry} />}

      {!loading && !error && dashboard && (
        <>
          <div className="grid grid-cols-2 gap-3">
            {/* Leads with the city's scale: the first thing the overview should
                establish is that this describes 491 buildings, not one. */}
            <StatCard
              label="Buildings"
              value={formatNumber(dashboard.buildings)}
              unit="OSM building locations"
              color="#e2e8f0"
              icon="🏙️"
            />
            <StatCard
              label="Avg Energy"
              value={formatNumber(dashboard.energy.average_consumption, 1)}
              unit="kW per reading"
              color="#38bdf8"
              icon="⚡"
            />
            <StatCard
              label="Avg Speed"
              value={formatNumber(dashboard.traffic.average_speed, 1)}
              unit="km/h"
              color="#f59e0b"
              icon="🚗"
            />
            <StatCard
              label="Avg AQI"
              value={formatNumber(dashboard.air_quality.average_aqi, 1)}
              unit={`max ${dashboard.air_quality.max_aqi}`}
              color="#a78bfa"
              icon="🌫️"
            />
            <StatCard
              label="Open Alerts"
              value={formatNumber(dashboard.alerts.open_count)}
              unit={`${dashboard.alerts.total} total`}
              color={
                dashboard.alerts.open_count > 20
                  ? '#ef4444'
                  : dashboard.alerts.open_count > 0
                    ? '#f59e0b'
                    : '#10b981'
              }
              icon="⚠️"
            />
          </div>

          <div className="text-xs text-slate-500">
            {formatNumber(dashboard.energy.reading_count)} energy readings ·{' '}
            {formatNumber(dashboard.traffic.total_vehicles)} vehicles counted
            city-wide
          </div>
        </>
      )}

      {selected ? (
        <SelectedBuildingDetails building={selected} />
      ) : (
        <div className="mt-6">
          <Empty message="Click a building in the 3D view to see its metrics" />
        </div>
      )}

      {dashboard && (
        <div className="text-[10px] text-slate-500 pt-2 border-t border-slate-700">
          Range {formatDateTime(dashboard.time_range.start_time)} →{' '}
          {formatDateTime(dashboard.time_range.end_time)}
        </div>
      )}
    </div>
  )
}
