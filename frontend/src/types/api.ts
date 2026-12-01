/**
 * TypeScript mirrors of the FastAPI response schemas.
 *
 * Field names and units match the backend exactly — energy is kW, traffic is
 * vehicles/hour, AQI is the 0-500 index. Nothing here is a percentage, which
 * is the main difference from the old mock store.
 *
 * Timestamps arrive as naive ISO strings (e.g. "2026-08-09T23:00:00") with no
 * timezone suffix, so they are kept as `string` and formatted explicitly
 * rather than being passed straight into `new Date()` for display.
 */

/**
 * building_type values actually present in the database.
 *
 * This is the curated OpenStreetMap vocabulary. It replaced the old synthetic
 * list, which had 'office' and 'school' (no real Faridabad record uses either)
 * and was missing clinic, education, government, transport and other — between
 * them 302 of the 491 buildings.
 */
export type BuildingType =
  | 'hospital'
  | 'clinic'
  | 'education'
  | 'government'
  | 'industrial'
  | 'commercial'
  | 'residential'
  | 'transport'
  | 'other'

export type CongestionLevel = 'low' | 'medium' | 'high'
export type AlertSeverity = 'low' | 'medium' | 'high' | 'critical'

/**
 * A real building imported from OpenStreetMap.
 *
 * `address`, `floors` and `area` are nullable because OSM genuinely does not
 * record them for most buildings — only 23 of 491 have `building:levels` and
 * 136 have a traced footprint. null means "not known", never zero, and the UI
 * must render it as Unknown rather than substituting a number.
 */
export interface Building {
  area_is_estimated: boolean
  floors_are_estimated: boolean
  id: number
  name: string
  address: string | null
  building_type: BuildingType
  floors: number | null
  /** Footprint area in m2. Never a campus/site polygon. */
  area: number | null
  latitude: number | null
  longitude: number | null
  osm_id: number | null
  osm_type: string | null
}

export interface TimeRangeInfo {
  start_time: string
  end_time: string
}

/* ---------------------------------------------------------------- KPIs -- */
export interface EnergyKPI {
  total_consumption: number
  average_consumption: number
  peak_consumption: number
  peak_timestamp: string | null
  reading_count: number
  building_count: number
}

export interface TrafficKPI {
  total_vehicles: number
  average_speed: number
  peak_vehicle_count: number
  peak_timestamp: string | null
  latest_congestion: CongestionLevel | null
  latest_reading_at: string | null
  reading_count: number
}

export interface AirQualityKPI {
  average_aqi: number
  max_aqi: number
  max_aqi_timestamp: string | null
  average_pm2_5: number
  average_pm10: number
  average_co2_level: number
  reading_count: number
}

/* -------------------------------------------------------------- Trends -- */
export interface EnergyTrendPoint {
  bucket: string
  total_consumption: number
  average_consumption: number
  reading_count: number
}

export interface EnergyTrend {
  time_range: TimeRangeInfo
  bucket: string
  building_id: number | null
  points: EnergyTrendPoint[]
}

export interface TrafficTrendPoint {
  bucket: string
  total_vehicles: number
  average_vehicles: number
  average_speed: number
  reading_count: number
}

export interface TrafficTrend {
  time_range: TimeRangeInfo
  bucket: string
  building_id: number | null
  points: TrafficTrendPoint[]
}

export interface AirQualityTrendPoint {
  bucket: string
  average_aqi: number
  max_aqi: number
  average_pm2_5: number
  average_pm10: number
  reading_count: number
}

export interface AirQualityTrend {
  time_range: TimeRangeInfo
  bucket: string
  building_id: number | null
  points: AirQualityTrendPoint[]
}

export interface PeakTrafficHour {
  hour: number
  average_vehicles: number
  average_speed: number
  reading_count: number
}

export interface CongestionDistributionItem {
  congestion_level: CongestionLevel
  reading_count: number
  percentage: number
  average_speed: number
  average_vehicles: number
}

export interface AqiCategoryItem {
  category: string
  reading_count: number
  percentage: number
}

/* --------------------------------------------------------- Comparisons -- */
export interface BuildingEnergyComparison {
  building_id: number
  name: string
  building_type: BuildingType
  area: number | null
  total_consumption: number
  average_consumption: number
  peak_consumption: number
  reading_count: number
  /** null when the building has no known footprint: unknown, not zero. */
  intensity_w_per_m2: number | null
}

/* -------------------------------------------------------------- Alerts -- */
export interface AlertListItem {
  id: number
  building_id: number | null
  alert_type: string
  severity: AlertSeverity
  message: string
  is_resolved: boolean
  created_at: string
  resolved_at: string | null
}

export interface AlertSummary {
  time_range: TimeRangeInfo
  total: number
  open_count: number
  resolved_count: number
  building_specific_count: number
  citywide_count: number
  by_severity: Record<string, number>
  by_type: Record<string, number>
  recent: AlertListItem[]
}

/* ----------------------------------------------------------- Dashboard -- */
export interface DashboardResponse {
  time_range: TimeRangeInfo
  buildings: number
  energy: EnergyKPI
  traffic: TrafficKPI
  air_quality: AirQualityKPI
  alerts: AlertSummary
}

/* ----------------------------------------------------------------- ML -- */
export interface AnomalyPoint {
  building_id: number
  building_name: string
  building_type: string
  timestamp: string
  observed_value: number
  expected_value: number
  z_score: number
  direction: 'above' | 'below'
}

/* ------------------------------------------------------ Cross-domain -- */
export interface CongestionAirQualityItem {
  congestion_level: CongestionLevel
  average_aqi: number
  average_pm2_5: number
  average_vehicles: number
  sample_size: number
}

export interface TrafficAirQualityAssociation {
  time_range: TimeRangeInfo
  by_congestion_level: CongestionAirQualityItem[]
  /** Pearson correlation of vehicle_count vs aqi, -1..1. Null if undefined. */
  correlation_vehicles_vs_aqi: number | null
  sample_size: number
  /** Backend-authored caveat: association, not causation. Display verbatim. */
  note: string
}

/* ------------------------------------------------- ML forecast / models -- */
export interface ForecastRequest {
  building_id: number
  horizon_hours: number
  /** Must stay false: the dashboard reads forecasts, it never records them. */
  persist: boolean
}

export interface ForecastPoint {
  target_timestamp: string
  predicted_value: number
  /** Traffic model only; absent for energy. */
  congestion_level?: string | null
}

export interface ForecastResponse {
  building_id: number
  model_name: string
  model_version: string
  target: string
  unit: string
  origin: string
  horizon_hours: number
  persisted: boolean
  persisted_ids: number[]
  points: ForecastPoint[]
  note: string
}

export interface ModelTestMetrics {
  mae: number
  rmse: number
  r2: number
  n_mae_pct: number
  n: number
}

export interface ModelInfo {
  model_name: string
  model_version: string
  version_tag: string
  target: string
  unit: string
  selected_estimator: string
  trained_at: string | null
  rows_train: number
  rows_test: number
  n_features: number
  test_metrics: ModelTestMetrics | null
  skill_vs_seasonal_naive: number | null
  data_note: string | null
}

export interface AnomalyResponse {
  start_time: string
  end_time: string
  building_id: number | null
  readings_evaluated: number
  anomaly_count: number
  anomaly_rate_pct: number
  z_threshold: number
  window_days: number
  anomalies: AnomalyPoint[]
}
