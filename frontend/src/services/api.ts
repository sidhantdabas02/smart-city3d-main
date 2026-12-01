/**
 * The single place the frontend talks to the backend.
 *
 * Every request goes through `request()`, so error handling, JSON parsing and
 * base-URL resolution exist once rather than in each component.
 */
import { DASHBOARD_RANGE } from '../config/analytics'
import type {
  AirQualityKPI,
  AirQualityTrend,
  AlertSummary,
  AnomalyResponse,
  AqiCategoryItem,
  Building,
  BuildingEnergyComparison,
  CongestionDistributionItem,
  DashboardResponse,
  EnergyKPI,
  EnergyTrend,
  ForecastRequest,
  ForecastResponse,
  ModelInfo,
  PeakTrafficHour,
  TrafficAirQualityAssociation,
  TrafficKPI,
  TrafficTrend,
} from '../types/api'

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

/** Error carrying the HTTP status so callers can distinguish 404 from 503. */
export class ApiError extends Error {
  // Declared explicitly rather than as a constructor parameter property:
  // this project enables `erasableSyntaxOnly`, which disallows that shorthand.
  readonly status?: number

  constructor(message: string, status?: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

type Params = Record<string, string | number | boolean | undefined | null>

function buildUrl(path: string, params?: Params): string {
  const url = new URL(path, API_BASE_URL)
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      // Skip undefined/null so the backend applies its own defaults.
      if (value !== undefined && value !== null) {
        url.searchParams.set(key, String(value))
      }
    }
  }
  return url.toString()
}

interface RequestOptions {
  /** JSON body. Its presence switches the request to POST. */
  body?: unknown
}

async function request<T>(
  path: string,
  params?: Params,
  signal?: AbortSignal,
  options?: RequestOptions,
): Promise<T> {
  const hasBody = options?.body !== undefined
  let response: Response
  try {
    response = await fetch(buildUrl(path, params), {
      signal,
      method: hasBody ? 'POST' : 'GET',
      headers: hasBody
        ? { Accept: 'application/json', 'Content-Type': 'application/json' }
        : { Accept: 'application/json' },
      body: hasBody ? JSON.stringify(options!.body) : undefined,
    })
  } catch (error) {
    // AbortError is deliberate cancellation, not a failure — rethrow as-is so
    // callers can ignore it instead of showing an error to the user.
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(
      `Cannot reach the API at ${API_BASE_URL}. Is the backend running?`,
    )
  }

  if (!response.ok) {
    // FastAPI errors are {"detail": ...}; fall back to the status text.
    let detail = response.statusText
    try {
      const body = await response.json()
      if (typeof body?.detail === 'string') detail = body.detail
    } catch {
      /* body was not JSON; keep statusText */
    }
    throw new ApiError(`${response.status} ${detail}`, response.status)
  }

  try {
    return (await response.json()) as T
  } catch {
    throw new ApiError('The API returned a response that was not valid JSON.')
  }
}

/* ------------------------------------------------------------ Buildings -- */
export const getBuildings = (signal?: AbortSignal) =>
  request<Building[]>('/buildings', { limit: 500 }, signal)

/*
 * Every analytics call below spreads DASHBOARD_RANGE, so all panels — city
 * KPIs, per-building KPIs, trends, alerts and anomalies — describe the exact
 * same window. Without it each request would fall back to the backend's
 * rolling "last 30 days from now", which drifts daily and clips the oldest
 * seeded rows. /buildings is the one exception: it has no time dimension.
 */

/* ------------------------------------------------------------ Dashboard -- */
export const getDashboardAnalytics = (signal?: AbortSignal) =>
  request<DashboardResponse>('/analytics/dashboard', { ...DASHBOARD_RANGE }, signal)

/* ------------------------------------------- Per-building KPI breakdown -- */
export const getBuildingEnergyKpis = (buildingId: number, signal?: AbortSignal) =>
  request<EnergyKPI>(
    '/analytics/energy/kpis',
    { ...DASHBOARD_RANGE, building_id: buildingId },
    signal,
  )

export const getBuildingTrafficKpis = (buildingId: number, signal?: AbortSignal) =>
  request<TrafficKPI>(
    '/analytics/traffic/kpis',
    { ...DASHBOARD_RANGE, building_id: buildingId },
    signal,
  )

export const getBuildingAirQualityKpis = (
  buildingId: number,
  signal?: AbortSignal,
) =>
  request<AirQualityKPI>(
    '/analytics/air-quality/kpis',
    { ...DASHBOARD_RANGE, building_id: buildingId },
    signal,
  )

/* --------------------------------------------------------------- Trends -- */
/*
 * Each of these takes an optional `buildingId`. Passing null asks for the
 * whole city; passing an id scopes the chart to that one building. Every one
 * of these endpoints already accepted `building_id` — the dashboard simply
 * never sent it, which is why the analytics column used to show identical
 * city-wide charts no matter which building was selected.
 *
 * `buildUrl` drops null/undefined params, so a null id sends no filter at all
 * rather than `building_id=null`.
 */
export const getEnergyTrend = (
  buildingId?: number | null,
  signal?: AbortSignal,
) =>
  request<EnergyTrend>(
    '/analytics/energy/trend',
    { ...DASHBOARD_RANGE, bucket: 'day', building_id: buildingId },
    signal,
  )

export const getTrafficTrend = (
  buildingId?: number | null,
  signal?: AbortSignal,
) =>
  request<TrafficTrend>(
    '/analytics/traffic/trend',
    { ...DASHBOARD_RANGE, bucket: 'day', building_id: buildingId },
    signal,
  )

export const getTrafficPeakHours = (
  buildingId?: number | null,
  signal?: AbortSignal,
) =>
  request<PeakTrafficHour[]>(
    '/analytics/traffic/peak-hours',
    { ...DASHBOARD_RANGE, building_id: buildingId },
    signal,
  )

export const getAirQualityTrend = (
  buildingId?: number | null,
  signal?: AbortSignal,
) =>
  request<AirQualityTrend>(
    '/analytics/air-quality/trend',
    { ...DASHBOARD_RANGE, bucket: 'day', building_id: buildingId },
    signal,
  )

export const getCongestionDistribution = (
  buildingId?: number | null,
  signal?: AbortSignal,
) =>
  request<CongestionDistributionItem[]>(
    '/analytics/traffic/congestion-distribution',
    { ...DASHBOARD_RANGE, building_id: buildingId },
    signal,
  )

export const getAirQualityCategories = (
  buildingId?: number | null,
  signal?: AbortSignal,
) =>
  request<AqiCategoryItem[]>(
    '/analytics/air-quality/categories',
    { ...DASHBOARD_RANGE, building_id: buildingId },
    signal,
  )

/* --------------------------------------------- Building energy ranking -- */
/** Powers 3D building colouring: intensity (W/m2) normalises for size. */
export const getEnergyByBuilding = (signal?: AbortSignal) =>
  request<BuildingEnergyComparison[]>(
    '/analytics/energy/by-building',
    { ...DASHBOARD_RANGE, limit: 500 },
    signal,
  )

/* --------------------------------------------------------------- Alerts -- */
export const getAlertsSummary = (signal?: AbortSignal) =>
  request<AlertSummary>(
    '/analytics/alerts/summary',
    { ...DASHBOARD_RANGE, recent_limit: 8 },
    signal,
  )

/* ------------------------------------------------------------ Anomalies -- */
export const getEnergyAnomalies = (signal?: AbortSignal) =>
  request<AnomalyResponse>(
    '/ml/anomalies/energy',
    { ...DASHBOARD_RANGE, limit: 8 },
    signal,
  )

/* ---------------------------------------------------------- Cross-domain -- */
/** Mean AQI per congestion level plus the vehicles-vs-AQI correlation. */
export const getTrafficVsAirQuality = (
  buildingId?: number | null,
  signal?: AbortSignal,
) =>
  request<TrafficAirQualityAssociation>(
    '/analytics/cross/traffic-vs-air-quality',
    { ...DASHBOARD_RANGE, building_id: buildingId },
    signal,
  )

/* ------------------------------------------------------------ ML models -- */
/** Registry of trained artifacts. Empty array means nothing is trained yet. */
export const getMlModels = (signal?: AbortSignal) =>
  request<ModelInfo[]>('/ml/models', undefined, signal)

/**
 * One-hour-ahead energy forecast, extended recursively to `horizonHours`.
 *
 * No DASHBOARD_RANGE here: the endpoint forecasts forward from the building's
 * latest reading, so a historical window would be meaningless.
 *
 * `persist` is pinned to false and is not a parameter — the dashboard reads
 * forecasts, it must never write rows into the predictions table.
 */
export const postEnergyForecast = (
  buildingId: number,
  horizonHours: number,
  signal?: AbortSignal,
) =>
  request<ForecastResponse>('/ml/energy/forecast', undefined, signal, {
    body: {
      building_id: buildingId,
      horizon_hours: horizonHours,
      persist: false,
    } satisfies ForecastRequest,
  })
