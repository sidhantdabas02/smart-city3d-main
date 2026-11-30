import { useMemo } from 'react'
import { Html } from '@react-three/drei'
import { useStore } from '../data/store'
import type { Building as BuildingData, BuildingEnergyComparison } from '../types/api'
import type { CityLayout, IntensityScale } from '../utils/layout'
import Building from './Building'

interface CityProps {
  buildings: BuildingData[]
  /** Per-building energy intensity from /analytics/energy/by-building. */
  energyByBuilding: BuildingEnergyComparison[]
  /** Geographic layout, computed once in App so the camera can share it. */
  cityLayout: CityLayout
  scale: IntensityScale
}

export default function City({
  buildings,
  energyByBuilding,
  cityLayout,
  scale,
}: CityProps) {
  const selectedBuildingId = useStore((s) => s.selectedBuildingId)
  const hoveredBuildingId = useStore((s) => s.hoveredBuildingId)
  const setSelectedBuildingId = useStore((s) => s.setSelectedBuildingId)
  const setHoveredBuildingId = useStore((s) => s.setHoveredBuildingId)

  const intensityById = useMemo(() => {
    const map = new Map<number, number | null>()
    for (const row of energyByBuilding) {
      map.set(row.building_id, row.intensity_w_per_m2)
    }
    return map
  }, [energyByBuilding])

  const byId = useMemo(
    () => new Map(buildings.map((b) => [b.id, b])),
    [buildings],
  )

  // Ground and grid track the real extent of the projected city, so they frame
  // the buildings instead of floating at a fixed 200-unit size. Sized off the
  // furthest building rather than the core, so no outlier ends up standing on
  // empty space, but only just — a much larger plane makes the city look lost.
  const ground = Math.max(cityLayout.radius * 1.35, 120)

  const hovered = hoveredBuildingId != null ? byId.get(hoveredBuildingId) : null
  const hoveredLayout =
    hoveredBuildingId != null ? cityLayout.layouts.get(hoveredBuildingId) : null

  return (
    <group>
      {/* Ground plane */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.1, 0]} receiveShadow>
        <planeGeometry args={[ground, ground]} />
        <meshStandardMaterial color="#111c2e" metalness={0.2} roughness={0.9} />
      </mesh>

      {/* Street grid, kept coarse so it reads as context rather than clutter. */}
      <gridHelper args={[ground, 34, '#1f3350', '#18273d']} position={[0, 0, 0]} />

      {buildings.map((building) => {
        const layout = cityLayout.layouts.get(building.id)
        if (!layout) return null
        return (
          <Building
            key={building.id}
            building={building}
            layout={layout}
            color={scale.colorFor(intensityById.get(building.id))}
            isSelected={selectedBuildingId === building.id}
            isHovered={hoveredBuildingId === building.id}
            onSelect={(id) =>
              setSelectedBuildingId(selectedBuildingId === id ? null : id)
            }
            onHover={setHoveredBuildingId}
          />
        )
      })}

      {/*
        One label for the building under the cursor, and only that one. A
        per-building label would mount 491 DOM nodes into the scene graph and
        cost far more than the buildings themselves.
      */}
      {hovered && hoveredLayout && (
        <Html
          position={[
            hoveredLayout.position[0],
            hoveredLayout.height + 2.5,
            hoveredLayout.position[2],
          ]}
          center
          distanceFactor={140}
          zIndexRange={[10, 0]}
        >
          <div className="pointer-events-none whitespace-nowrap rounded bg-slate-900/90 px-2 py-1 text-center shadow-lg ring-1 ring-slate-600">
            <div className="text-[11px] font-medium text-slate-100">
              {hovered.name}
            </div>
            <div className="text-[9px] uppercase tracking-wide text-slate-400">
              {hovered.building_type}
            </div>
          </div>
        </Html>
      )}
    </group>
  )
}
