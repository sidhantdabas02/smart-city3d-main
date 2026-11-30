/**
 * Formatting helpers.
 *
 * The backend returns naive ISO timestamps with no timezone suffix
 * ("2026-08-09T23:00:00"). Passing those to `new Date()` makes the browser
 * interpret them in the local timezone, which silently shifts every label by
 * the UTC offset. These helpers read the string directly instead, so what is
 * displayed is exactly what the database stored.
 */

const MONTHS = [
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
]

function parts(iso: string) {
  const [date, time = ''] = iso.split('T')
  const [y, m, d] = date.split('-').map(Number)
  const [hh = '00', mm = '00'] = time.split(':')
  return { y, m, d, hh, mm }
}

/** "2026-08-09T23:00:00" -> "Aug 9" */
export function formatDay(iso: string | null | undefined): string {
  if (!iso) return '—'
  const { m, d } = parts(iso)
  return `${MONTHS[(m ?? 1) - 1]} ${d}`
}

/** "2026-08-09T23:00:00" -> "Aug 9, 23:00" */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const { m, d, hh, mm } = parts(iso)
  return `${MONTHS[(m ?? 1) - 1]} ${d}, ${hh}:${mm}`
}

/** Compact number formatting for KPI tiles. */
export function formatNumber(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
  if (Math.abs(value) >= 1_000) return `${(value / 1_000).toFixed(1)}k`
  return value.toFixed(digits)
}
