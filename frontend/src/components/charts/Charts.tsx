/**
 * Minimal dependency-free SVG charts.
 *
 * recharts was attempted first but could not be installed in this environment
 * (its dependency chain resolves to immer@^11.1.8, which does not exist on the
 * registry). Rather than add a second charting library or force peer-dep
 * overrides, these two primitives cover everything the dashboard needs and
 * inherit the existing Tailwind dark styling exactly.
 */

interface Point {
  label: string
  value: number
}

const fmt = (n: number) =>
  n >= 1000 ? `${(n / 1000).toFixed(1)}k` : n.toFixed(n < 10 ? 1 : 0)

export function LineChart({
  points,
  color = '#38bdf8',
  unit = '',
  height = 120,
}: {
  points: Point[]
  color?: string
  unit?: string
  height?: number
}) {
  if (points.length === 0) {
    return <p className="text-xs text-slate-500">No data in range.</p>
  }

  const width = 320
  const padY = 8
  const values = points.map((p) => p.value)
  const min = Math.min(...values)
  const max = Math.max(...values)
  const span = max - min || 1

  const x = (i: number) =>
    points.length === 1 ? width / 2 : (i / (points.length - 1)) * width
  const y = (v: number) =>
    height - padY - ((v - min) / span) * (height - padY * 2)

  const line = points.map((p, i) => `${x(i)},${y(p.value)}`).join(' ')
  const area = `0,${height} ${line} ${width},${height}`

  return (
    <div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        className="w-full"
        style={{ height }}
        role="img"
        aria-label={`Trend chart, ${points.length} points`}
      >
        <polygon points={area} fill={color} opacity={0.12} />
        <polyline
          points={line}
          fill="none"
          stroke={color}
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      <div className="flex justify-between text-[10px] text-slate-500 mt-1">
        <span>{points[0].label}</span>
        <span>
          min {fmt(min)} · max {fmt(max)} {unit}
        </span>
        <span>{points[points.length - 1].label}</span>
      </div>
    </div>
  )
}

export function BarChart({
  points,
  color = '#a78bfa',
  unit = '',
  height = 120,
}: {
  points: Point[]
  color?: string
  unit?: string
  height?: number
}) {
  if (points.length === 0) {
    return <p className="text-xs text-slate-500">No data in range.</p>
  }

  const max = Math.max(...points.map((p) => p.value)) || 1

  return (
    <div>
      <div className="flex items-end gap-[2px]" style={{ height }}>
        {points.map((p) => (
          <div
            key={p.label}
            className="flex-1 rounded-t transition-all"
            style={{
              height: `${Math.max((p.value / max) * 100, 2)}%`,
              backgroundColor: color,
            }}
            title={`${p.label}: ${p.value.toFixed(1)} ${unit}`}
          />
        ))}
      </div>
      <div className="flex justify-between text-[10px] text-slate-500 mt-1">
        <span>{points[0].label}</span>
        <span>peak {fmt(max)} {unit}</span>
        <span>{points[points.length - 1].label}</span>
      </div>
    </div>
  )
}

export interface DistributionItem {
  label: string
  value: number
  percentage: number
}

/** Horizontal share bars, used for AQI category and congestion distributions. */
export function DistributionBars({
  items,
  colors,
  formatValue = (item) => `${item.percentage.toFixed(1)}%`,
}: {
  items: DistributionItem[]
  colors: Record<string, string>
  /** Right-hand label. Defaults to the share as a percentage. */
  formatValue?: (item: DistributionItem) => string
}) {
  if (items.length === 0) {
    return <p className="text-xs text-slate-500">No data in range.</p>
  }
  return (
    <div className="space-y-2">
      {items.map((item) => (
        <div key={item.label}>
          <div className="flex justify-between text-xs mb-1">
            <span className="text-slate-300">{item.label}</span>
            <span className="text-slate-400 font-mono">
              {formatValue(item)}
            </span>
          </div>
          <div className="h-2 bg-slate-700 rounded-full overflow-hidden">
            <div
              className="h-full rounded-full"
              style={{
                width: `${item.percentage}%`,
                backgroundColor: colors[item.label] ?? '#64748b',
              }}
            />
          </div>
        </div>
      ))}
    </div>
  )
}
