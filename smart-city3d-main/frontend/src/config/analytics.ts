/**
 * The single analytics window used by every panel.
 *
 * WHY THIS EXISTS
 * Without an explicit range the backend defaults each request to "the last 30
 * days from now". Because the seeded history is fixed while `now` keeps
 * moving, that default silently trims the oldest rows — the dashboard was
 * reporting 13,040 of 14,400 energy readings and 170 of 186 alerts. Pinning
 * one range here makes every panel agree and covers the whole dataset.
 *
 * WHY THESE DATES
 * They are the actual extent of the generated telemetry in this database:
 *   readings   2026-07-16 13:00  ->  2026-08-15 12:00   (491 buildings x 720 h)
 * `end_time` is exclusive in the backend filter (`timestamp < end`), so it is
 * set one hour past the last reading to include it.
 *
 * IF YOU RE-SEED with a different window, update these two values.
 * `python -m scripts.generate_city_telemetry` prints the exact literal to
 * paste here when it finishes. Or verify by hand with:
 *   SELECT min(timestamp), max(timestamp) FROM energy_readings;
 *
 * Format note: no timezone suffix. The backend stores naive timestamps and
 * normalises aware input to naive UTC, so sending a bare local-style ISO
 * string is what keeps the filter aligned with the stored values.
 */
export interface AnalyticsRange {
  start_time: string
  end_time: string
}

export const DASHBOARD_RANGE: AnalyticsRange = {
  start_time: '2026-07-16T13:00:00',
  end_time: '2026-08-15T13:00:00',
}
