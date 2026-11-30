import { useStore } from '../../data/store'
import { useApi } from '../../hooks/useApi'
import {
  getAirQualityCategories,
  getAirQualityTrend,
  getEnergyTrend,
  getTrafficPeakHours,
  getTrafficTrend,
  getTrafficVsAirQuality,
  getCongestionDistribution,
} from '../../services/api'
import type { Building, TrafficAirQualityAssociation } from '../../types/api'
import { formatDay, formatNumber } from '../../utils/format'
import { BarChart, DistributionBars, LineChart } from '../charts/Charts'
import { Empty, ErrorState, Loading } from './States'

/** Matches the congestion palette already used elsewhere in the dashboard. */
const CONGESTION_COLORS: Record<string, string> = {
  low: '#10b981',
  medium: '#f59e0b',
  high: '#ef4444',
}

const AQI_COLORS: Record<string, string> = {
  Good: '#22c55e',
  Moderate: '#eab308',
  'Unhealthy for Sensitive Groups': '#f97316',
  Unhealthy: '#ef4444',
  'Very Unhealthy': '#a855f7',
  Hazardous: '#7f1d1d',
}

function Section({
  title,
  subtitle,
  children,
}: {
  title: string
  subtitle?: string
  children: React.ReactNode
}) {
  return (
    <div className="bg-slate-700/30 rounded-lg p-4 border border-slate-600">
      <div className="mb-3">
        <h3 className="text-sm font-semibold text-white">{title}</h3>
        {subtitle && <p className="text-[10px] text-slate-500">{subtitle}</p>}
      </div>
      {children}
    </div>
  )
}

/**
 * Renders one chart section's three non-success states.
 * Returns null when there is data to draw, so the caller renders the chart.
 */
function SectionState({
  loading,
  error,
  onRetry,
  isEmpty,
}: {
  loading: boolean
  error: string | null
  onRetry: () => void
  isEmpty: boolean
}) {
  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={onRetry} />
  if (isEmpty) return <Empty message="No data in this time range." />
  return null
}

interface AnalyticsPanelProps {
  /** Used only to name the selected building in the scope header. */
  buildings: Building[]
}

/**
 * The seven analytics charts.
 *
 * SCOPE FOLLOWS THE SELECTION. With no building selected these describe the
 * whole 491-building city; select one and every chart re-requests scoped to it.
 * The endpoints always supported `building_id`; the panel previously never
 * passed it, so the charts were identical for every building and the selection
 * appeared to do nothing here.
 *
 * The city-wide KPI cards in the left column deliberately do NOT follow the
 * selection — that panel is the city overview, and something on screen should
 * always describe the whole city.
 */
export default function AnalyticsPanel({ buildings }: AnalyticsPanelProps) {
  const selectedBuildingId = useStore((s) => s.selectedBuildingId)
  const setSelectedBuildingId = useStore((s) => s.setSelectedBuildingId)
  const selected = buildings.find((b) => b.id === selectedBuildingId) ?? null

  // Each chart owns its request, so one failing endpoint leaves the others
  // rendered rather than blanking the whole panel. useApi aborts the in-flight
  // request when the id changes, so switching buildings quickly cannot leave a
  // slow earlier response painting over the current one.
  const scope = selectedBuildingId
  const energy = useApi((signal) => getEnergyTrend(scope, signal), [scope])
  const traffic = useApi((signal) => getTrafficTrend(scope, signal), [scope])
  const peakHours = useApi((signal) => getTrafficPeakHours(scope, signal), [scope])
  const air = useApi((signal) => getAirQualityTrend(scope, signal), [scope])
  const categories = useApi((signal) => getAirQualityCategories(scope, signal), [scope])
  const crossDomain = useApi((signal) => getTrafficVsAirQuality(scope, signal), [scope])
  const congestion = useApi((signal) => getCongestionDistribution(scope, signal), [scope])

  return (
    <div className="space-y-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold text-white">Analytics</h2>
        {selected && (
          <button
            onClick={() => setSelectedBuildingId(null)}
            className="text-[10px] text-slate-400 hover:text-amber-300 underline underline-offset-2 shrink-0"
          >
            Show whole city
          </button>
        )}
      </div>

      {/* Says what the charts below are counting. Without it a single
          building's trend is indistinguishable from the city's. */}
      <div
        className={`rounded-md px-3 py-2 text-[11px] ring-1 ${
          selected
            ? 'bg-amber-500/10 text-amber-200 ring-amber-500/30'
            : 'bg-slate-700/40 text-slate-300 ring-slate-600'
        }`}
      >
        {selected ? (
          <>
            Scoped to <span className="font-semibold">{selected.name}</span>
            <span className="text-amber-200/70"> · {selected.building_type}</span>
          </>
        ) : (
          <>
            City-wide — all{' '}
            <span className="font-semibold">{buildings.length || 491}</span>{' '}
            buildings. Select one to scope these charts.
          </>
        )}
      </div>

      <Section title="Energy consumption" subtitle="Daily total, kW">
        <SectionState
          loading={energy.loading}
          error={energy.error}
          onRetry={energy.reload}
          isEmpty={energy.data?.points.length === 0}
        />
        {!energy.loading && !energy.error && !!energy.data?.points.length && (
          <LineChart
            color="#38bdf8"
            unit="kW"
            points={energy.data.points.map((p) => ({
              label: formatDay(p.bucket),
              value: p.total_consumption,
            }))}
          />
        )}
      </Section>

      <Section title="Traffic volume" subtitle="Daily vehicle count">
        <SectionState
          loading={traffic.loading}
          error={traffic.error}
          onRetry={traffic.reload}
          isEmpty={traffic.data?.points.length === 0}
        />
        {!traffic.loading && !traffic.error && !!traffic.data?.points.length && (
          <LineChart
            color="#f59e0b"
            unit="vehicles"
            points={traffic.data.points.map((p) => ({
              label: formatDay(p.bucket),
              value: p.total_vehicles,
            }))}
          />
        )}
      </Section>

      <Section title="Traffic by hour of day" subtitle="Average vehicles per hour">
        <SectionState
          loading={peakHours.loading}
          error={peakHours.error}
          onRetry={peakHours.reload}
          isEmpty={peakHours.data?.length === 0}
        />
        {!peakHours.loading && !peakHours.error && !!peakHours.data?.length && (
          <BarChart
            color="#fb923c"
            unit="veh/h"
            points={[...peakHours.data]
              // The endpoint returns busiest-first; sort by hour so the
              // rush-hour shape is readable left-to-right.
              .sort((a, b) => a.hour - b.hour)
              .map((p) => ({
                label: `${String(p.hour).padStart(2, '0')}:00`,
                value: p.average_vehicles,
              }))}
          />
        )}
      </Section>

      <Section
        title="Congestion distribution"
        subtitle="Share of traffic readings per level"
      >
        <SectionState
          loading={congestion.loading}
          error={congestion.error}
          onRetry={congestion.reload}
          isEmpty={congestion.data?.length === 0}
        />
        {!congestion.loading && !congestion.error && !!congestion.data?.length && (
          <DistributionBars
            colors={CONGESTION_COLORS}
            items={congestion.data.map((c) => ({
              label: c.congestion_level,
              value: c.reading_count,
              percentage: c.percentage,
            }))}
            // Percentage alone hides how much data each level rests on, so the
            // reading count is shown alongside it.
            formatValue={(item) =>
              `${formatNumber(item.value)} · ${item.percentage.toFixed(1)}%`
            }
          />
        )}
      </Section>

      <Section title="Air quality" subtitle="Daily average AQI">
        <SectionState
          loading={air.loading}
          error={air.error}
          onRetry={air.reload}
          isEmpty={air.data?.points.length === 0}
        />
        {!air.loading && !air.error && !!air.data?.points.length && (
          <LineChart
            color="#a78bfa"
            unit="AQI"
            points={air.data.points.map((p) => ({
              label: formatDay(p.bucket),
              value: p.average_aqi,
            }))}
          />
        )}
      </Section>

      <Section title="AQI categories" subtitle="Share of readings per band">
        <SectionState
          loading={categories.loading}
          error={categories.error}
          onRetry={categories.reload}
          isEmpty={categories.data?.length === 0}
        />
        {!categories.loading && !categories.error && !!categories.data?.length && (
          <DistributionBars
            colors={AQI_COLORS}
            items={categories.data.map((c) => ({
              label: c.category,
              value: c.reading_count,
              percentage: c.percentage,
            }))}
          />
        )}
      </Section>

      <Section
        title="Traffic vs air quality"
        subtitle="Air quality measured at each congestion level"
      >
        <SectionState
          loading={crossDomain.loading}
          error={crossDomain.error}
          onRetry={crossDomain.reload}
          isEmpty={crossDomain.data?.by_congestion_level.length === 0}
        />
        {!crossDomain.loading &&
          !crossDomain.error &&
          !!crossDomain.data?.by_congestion_level.length && (
            <CrossDomainView data={crossDomain.data} />
          )}
      </Section>
    </div>
  )
}

/**
 * Mean AQI per congestion level.
 *
 * DistributionBars is not reused here: it renders its value as a percentage,
 * and AQI is an index, so it would print "73.6%" for an AQI of 73.6. The bar
 * styling below matches it deliberately, but each bar is scaled against the
 * highest AQI in the set rather than against 100.
 */
function CrossDomainView({ data }: { data: TrafficAirQualityAssociation }) {
  const rows = data.by_congestion_level
  const maxAqi = Math.max(...rows.map((r) => r.average_aqi), 1)

  return (
    <div className="space-y-3">
      {rows.map((row) => (
        <div key={row.congestion_level}>
          <div className="flex justify-between text-xs mb-1">
            <span className="text-slate-300 capitalize">
              {row.congestion_level} congestion
            </span>
            <span className="font-mono text-slate-200">
              AQI {formatNumber(row.average_aqi, 1)}
            </span>
          </div>
          <div className="h-2 bg-slate-700 rounded-full overflow-hidden">
            <div
              className="h-full rounded-full"
              style={{
                width: `${(row.average_aqi / maxAqi) * 100}%`,
                backgroundColor: CONGESTION_COLORS[row.congestion_level],
              }}
            />
          </div>
          <div className="flex justify-between text-[10px] text-slate-500 mt-1">
            <span>
              PM2.5 {formatNumber(row.average_pm2_5, 1)} µg/m³ ·{' '}
              {formatNumber(row.average_vehicles)} veh/h
            </span>
            <span>n={formatNumber(row.sample_size)}</span>
          </div>
        </div>
      ))}

      <div className="pt-2 border-t border-slate-700 space-y-1">
        <div className="flex justify-between text-xs">
          <span className="text-slate-400">Correlation (vehicles vs AQI)</span>
          <span className="font-mono text-slate-200">
            {data.correlation_vehicles_vs_aqi === null
              ? '—'
              : data.correlation_vehicles_vs_aqi.toFixed(3)}
          </span>
        </div>
        <p className="text-[10px] text-slate-500">
          {formatNumber(data.sample_size)} paired readings
        </p>
        {/* Backend-authored caveat, shown verbatim so the figure is never
            read as proof of causation. */}
        <p className="text-[10px] text-slate-500 leading-relaxed pt-1">
          {data.note}
        </p>
      </div>
    </div>
  )
}
