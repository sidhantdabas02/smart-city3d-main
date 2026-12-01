import { useEffect, useMemo, useRef } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { OrbitControls, Stars } from '@react-three/drei'
import { MOUSE } from 'three'
import City from './scenes/City'
import Header from './components/layout/Header'
import StatsPanel from './components/ui/StatsPanel'
import AnalyticsPanel from './components/ui/AnalyticsPanel'
import AlertsPanel from './components/ui/AlertsPanel'
import AnomaliesPanel from './components/ui/AnomaliesPanel'
import ForecastPanel from './components/ui/ForecastPanel'
import LeaderboardPanel from './components/ui/LeaderboardPanel'
import { ErrorState, Loading } from './components/ui/States'
import { useApi } from './hooks/useApi'
import {
  getBuildings,
  getDashboardAnalytics,
  getEnergyByBuilding,
} from './services/api'
import { formatDay, formatNumber } from './utils/format'
import {
  buildIntensityScale,
  layoutBuildings,
  UNKNOWN_INTENSITY_COLOR,
} from './utils/layout'
import './index.css'

/**
 * Frames the camera on the projected city once its real extent is known.
 *
 * The Canvas `camera` prop is only read at mount, but the city's size is not
 * known until /buildings resolves, so the initial framing would otherwise be a
 * guess that no longer matches a 420-unit-wide map.
 */
function CameraRig({ radius }: { radius: number }) {
  const { camera } = useThree()
  const applied = useRef<number | null>(null)

  useEffect(() => {
    if (radius <= 0 || applied.current === radius) return
    applied.current = radius
    const distance = radius * 1.45
    camera.position.set(distance * 0.7, distance * 0.62, distance * 0.7)
    // The far plane must clear the whole map or the far edge gets clipped.
    if ('far' in camera) {
      camera.far = Math.max(2000, distance * 6)
      camera.updateProjectionMatrix()
    }
    camera.lookAt(0, 0, 0)
  }, [camera, radius])

  return null
}

export default function App() {
  // The 3D scene needs the building list; colouring needs per-building energy
  // intensity. Both are fetched once here and passed down, so the scene does
  // not re-request them on every interaction.
  const buildings = useApi((signal) => getBuildings(signal), [])
  const energyByBuilding = useApi((signal) => getEnergyByBuilding(signal), [])
  const dashboard = useApi((signal) => getDashboardAnalytics(signal), [])

  // Layout is computed here rather than inside City so the camera rig and the
  // ground plane can share the city's real extent without recomputing it.
  const cityLayout = useMemo(
    () => layoutBuildings(buildings.data ?? []),
    [buildings.data],
  )

  // Colour thresholds come from the loaded data, not from constants — see
  // buildIntensityScale for why fixed cut-points no longer work.
  const scale = useMemo(
    () =>
      buildIntensityScale(
        (energyByBuilding.data ?? []).map((r) => r.intensity_w_per_m2),
      ),
    [energyByBuilding.data],
  )

  const rangeLabel = dashboard.data
    ? `${formatDay(dashboard.data.time_range.start_time)} – ${formatDay(
        dashboard.data.time_range.end_time,
      )}`
    : null

  const legendBands =
    scale.q1 != null && scale.q2 != null && scale.q3 != null
      ? [
          ['#10b981', `< ${formatNumber(scale.q1, 1)}`],
          ['#84cc16', `${formatNumber(scale.q1, 1)} – ${formatNumber(scale.q2, 1)}`],
          ['#f59e0b', `${formatNumber(scale.q2, 1)} – ${formatNumber(scale.q3, 1)}`],
          ['#ef4444', `> ${formatNumber(scale.q3, 1)}`],
        ]
      : []

  return (
    <div className="flex h-screen w-screen flex-col bg-slate-900 text-slate-100">
      <Header
        rangeLabel={rangeLabel}
        buildingCount={buildings.data?.length ?? null}
      />

      <div className="flex flex-1 overflow-hidden">
        {/* Left — city KPIs, ranking and the selected building's forecast */}
        <div className="w-80 shrink-0 border-r border-slate-700 bg-slate-800/50 p-4 overflow-y-auto">
          <StatsPanel
            dashboard={dashboard.data}
            loading={dashboard.loading}
            error={dashboard.error}
            onRetry={dashboard.reload}
            buildings={buildings.data ?? []}
          />
          {/* Reuses the by-building response already fetched above for the 3D
              colouring — no second request. Placed before the forecast so a
              building can be picked from the ranking and then forecast. */}
          <LeaderboardPanel
            data={energyByBuilding.data}
            loading={energyByBuilding.loading}
            error={energyByBuilding.error}
            onRetry={energyByBuilding.reload}
          />
          {/* Building-scoped, so it sits beside the building's historical
              metrics rather than lengthening the analytics column. */}
          <ForecastPanel />
        </div>

        {/* Center — 3D city */}
        <div className="flex-1 relative min-w-0">
          <Canvas
            camera={{ position: [300, 260, 300], fov: 55, far: 4000 }}
            className="bg-gradient-to-b from-slate-950 via-slate-900 to-slate-800"
          >
            <ambientLight intensity={0.55} />
            <directionalLight
              position={[200, 300, 120]}
              intensity={0.9}
              castShadow
            />
            <pointLight position={[-180, 120, -180]} intensity={0.4} color="#3b82f6" />
            <hemisphereLight args={['#93c5fd', '#0f172a', 0.35]} />

            {buildings.data && (
              <City
                buildings={buildings.data}
                energyByBuilding={energyByBuilding.data ?? []}
                cityLayout={cityLayout}
                scale={scale}
              />
            )}

            <CameraRig radius={cityLayout.coreRadius} />

            <Stars radius={900} depth={120} count={4000} factor={6} saturation={0} fade />

            <OrbitControls
              enablePan
              enableZoom
              enableRotate
              /*
                Damping is ON by default in drei, which makes the camera coast
                after the button is released — it feels like the scene rotates
                on plain mouse movement. Off means the view moves only while a
                button is actually held, and stops the instant you let go.
              */
              enableDamping={false}
              rotateSpeed={0.7}
              /*
                Explicit button map: left drag rotates, right drag pans, middle
                dollies. Stated rather than relied on so the interaction cannot
                drift if a dependency changes its defaults.
              */
              mouseButtons={{
                LEFT: MOUSE.ROTATE,
                MIDDLE: MOUSE.DOLLY,
                RIGHT: MOUSE.PAN,
              }}
              maxPolarAngle={Math.PI / 2.1}
              minDistance={20}
              /* Scales with the city so you can always pull back far enough
                 to see all 491 buildings at once. */
              maxDistance={Math.max(400, cityLayout.radius * 3.2)}
            />
          </Canvas>

          {/* Scene-level loading / error overlays */}
          {buildings.loading && (
            <div className="absolute inset-0 flex items-center justify-center bg-slate-900/60">
              <Loading label="Loading city…" />
            </div>
          )}
          {!buildings.loading && buildings.error && (
            <div className="absolute inset-0 flex items-center justify-center p-8">
              <div className="max-w-md w-full">
                <ErrorState message={buildings.error} onRetry={buildings.reload} />
              </div>
            </div>
          )}
          {!buildings.loading && !buildings.error && buildings.data?.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center">
              <p className="text-slate-400 text-sm">
                No buildings returned by the API.
              </p>
            </div>
          )}

          {/* Scene caption — says what is being looked at within a few seconds */}
          <div className="absolute top-4 left-4 rounded-lg bg-slate-900/75 px-3 py-2 ring-1 ring-slate-700">
            <div className="text-sm font-semibold text-slate-100">
              Faridabad · {buildings.data?.length ?? '—'} buildings
            </div>
            <div className="text-[10px] text-slate-400">
              OSM locations with original and estimated building dimensions
            </div>
          </div>

          <div className="absolute bottom-4 left-4 text-xs text-slate-400 bg-slate-900/70 px-3 py-2 rounded">
            🖱️ Drag to rotate • Scroll to zoom • Click a building for details
          </div>

          {/* Legend for the energy-intensity colouring. Thresholds are the live
              quartiles of the loaded data, so the labels always match what is
              actually on screen. */}
          <div className="absolute bottom-4 right-4 text-[10px] bg-slate-900/70 px-3 py-2 rounded space-y-1">
            <div className="text-slate-400 mb-1">
              Energy intensity (W/m², quartiles)
            </div>
            {legendBands.map(([color, label]) => (
              <div key={label} className="flex items-center gap-2">
                <span
                  className="w-2.5 h-2.5 rounded-sm"
                  style={{ backgroundColor: color }}
                />
                <span className="text-slate-300">{label}</span>
              </div>
            ))}
            <div className="flex items-center gap-2 pt-1 border-t border-slate-700">
              <span
                className="w-2.5 h-2.5 rounded-sm"
                style={{ backgroundColor: UNKNOWN_INTENSITY_COLOR }}
              />
              <span className="text-slate-300">
                Unknown - insufficient data
              </span>
            </div>
          </div>
        </div>

        {/* Right — analytics, alerts, anomalies */}
        <div className="w-96 shrink-0 border-l border-slate-700 bg-slate-800/50 p-4 flex flex-col gap-6 overflow-y-auto">
          <AnalyticsPanel buildings={buildings.data ?? []} />
          <AlertsPanel />
          <AnomaliesPanel />
        </div>
      </div>

      {/*
        Provenance, stated plainly. The buildings are real; the telemetry is
        not, and must never be described as live or measured.
      */}
      <footer className="shrink-0 border-t border-slate-700 bg-slate-900 px-4 py-1.5 text-[10px] leading-relaxed text-slate-500 flex flex-wrap gap-x-4 gap-y-0.5">
        <span>
          Building &amp; geographic data:{' '}
          <span className="text-slate-400">OpenStreetMap contributors (ODbL)</span>
        </span>
        <span>
          Telemetry:{' '}
          <span className="text-slate-400">
            synthetic/simulated data for demonstration — not live sensor
            measurements
          </span>
        </span>
      </footer>
    </div>
  )
}
