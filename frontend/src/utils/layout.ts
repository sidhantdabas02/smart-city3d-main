import type { Building, BuildingType } from '../types/api'

/**
 * Turns the backend's building list into 3D geometry.
 *
 * POSITIONS ARE GEOGRAPHIC.
 * Every building carries its real OpenStreetMap latitude/longitude, so the
 * scene is an equirectangular projection of Faridabad rather than an arbitrary
 * grid keyed on database id. Buildings that are neighbours in the real city are
 * neighbours here, which is what makes the sectors, the industrial belt and the
 * metro corridor legible.
 *
 * THE VERTICAL AXIS IS NOT TO SCALE, AND CANNOT BE.
 * The city spans ~25 km east-west. At true scale a six-storey building would be
 * roughly 0.3 world units tall — invisible. Vertical exaggeration is standard
 * for city visualisation, and it is the reason height here is a presentation
 * quantity, never a claim about the real building. See `heightFor`.
 */

/** World-space width the whole city is mapped into. Sets the camera's scale. */
const CITY_EXTENT = 420

/** Footprint bounds in world units, so one warehouse cannot swallow a sector. */
const MIN_FOOTPRINT = 2.0
const MAX_FOOTPRINT = 7.0

const MIN_HEIGHT = 3.5
const MAX_HEIGHT = 34

/** World units per storey. Pure exaggeration — see the note above. */
const UNITS_PER_FLOOR = 2.6

/**
 * Presentation-only heights for the 468 buildings where OSM records no
 * `building:levels`.
 *
 * These are NOT floor counts and are never displayed as such: the UI shows
 * "Unknown" for those buildings' floors. They exist so the skyline has shape
 * instead of 468 identical stubs, and they are chosen to match what the type
 * usually looks like in Faridabad — a metro station is low and wide, a hospital
 * block is tall.
 */
const FALLBACK_HEIGHT: Record<BuildingType, number> = {
  hospital: 14,
  clinic: 6,
  education: 9,
  government: 11,
  industrial: 8,
  commercial: 12,
  residential: 10,
  transport: 7,
  other: 7,
}

/** Footprint used when OSM has no traced polygon, in square metres. */
const FALLBACK_AREA: Record<BuildingType, number> = {
  hospital: 3500,
  clinic: 260,
  education: 2600,
  government: 1600,
  industrial: 4200,
  commercial: 1300,
  residential: 950,
  transport: 4600,
  other: 850,
}

export interface BuildingLayout {
  position: [number, number, number]
  width: number
  depth: number
  height: number
  /** True when `height` came from real `building:levels`, false when invented. */
  heightIsReal: boolean
}

export interface CityLayout {
  layouts: Map<number, BuildingLayout>
  /** Distance to the furthest building. Sizes the ground plane and zoom-out. */
  radius: number
  /**
   * Distance covering most of the city (85th percentile).
   *
   * The camera frames THIS, not `radius`. Faridabad's mapped buildings include
   * a handful of far outliers — a school 12 km from the centre pushes `radius`
   * out far enough that framing on it shrinks the dense urban core to a smudge.
   * Framing the core instead fills the view with the part worth looking at, and
   * the outliers are still reachable by zooming out.
   */
  coreRadius: number
}

const clamp = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value))

/**
 * Small deterministic value in [0,1) derived from the building id.
 *
 * Deterministic on purpose: the same building must get the same silhouette on
 * every reload, otherwise the city reshuffles each time the page is opened.
 */
function hashUnit(id: number): number {
  let h = Math.imul(id ^ 0x9e3779b9, 0x85ebca6b)
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35)
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296
}

function heightFor(building: Building): { height: number; heightIsReal: boolean } {
  if (building.floors != null && building.floors > 0) {
    return {
      height: clamp(building.floors * UNITS_PER_FLOOR, MIN_HEIGHT, MAX_HEIGHT),
      heightIsReal: true,
    }
  }
  const base = FALLBACK_HEIGHT[building.building_type] ?? FALLBACK_HEIGHT.other
  // +/-30% so buildings of one type still differ from each other.
  const varied = base * (0.7 + 0.6 * hashUnit(building.id))
  return { height: clamp(varied, MIN_HEIGHT, MAX_HEIGHT), heightIsReal: false }
}

function footprintFor(building: Building): number {
  const area =
    building.area != null && building.area > 0
      ? building.area
      : (FALLBACK_AREA[building.building_type] ?? FALLBACK_AREA.other) *
        (0.75 + 0.5 * hashUnit(building.id + 977))
  // sqrt(area) is the side of an equivalent square; the divisor brings real
  // square metres into the world scale chosen above.
  return clamp(Math.sqrt(area) / 9, MIN_FOOTPRINT, MAX_FOOTPRINT)
}

/**
 * Nudges apart buildings that would otherwise be stacked on top of each other.
 *
 * 93 of the 491 buildings have a real neighbour within 50 m, and 21 within
 * 20 m — clinics on the same street, blocks of one hospital campus. At the
 * scale the city is drawn, those would render as a single blob. This pass moves
 * only the pairs that actually overlap, by a bounded amount, so local density
 * still reads as density while individual buildings stay clickable.
 *
 * Displacement is capped, so a building never travels far enough to end up in
 * the wrong part of town.
 */
function relaxOverlaps(
  points: { id: number; x: number; z: number; r: number }[],
  iterations = 6,
): void {
  const maxShift = 6
  const origin = new Map(points.map((p) => [p.id, { x: p.x, z: p.z }]))

  for (let pass = 0; pass < iterations; pass += 1) {
    for (let i = 0; i < points.length; i += 1) {
      for (let j = i + 1; j < points.length; j += 1) {
        const a = points[i]
        const b = points[j]
        const wanted = (a.r + b.r) * 0.62
        let dx = b.x - a.x
        let dz = b.z - a.z
        let dist = Math.hypot(dx, dz)
        if (dist >= wanted) continue

        if (dist < 1e-4) {
          // Exactly coincident: separate along a stable per-pair direction so
          // the result does not depend on iteration order.
          const angle = hashUnit(a.id * 31 + b.id) * Math.PI * 2
          dx = Math.cos(angle)
          dz = Math.sin(angle)
          dist = 1e-4
        }
        const push = ((wanted - dist) / dist) * 0.5
        a.x -= dx * push
        a.z -= dz * push
        b.x += dx * push
        b.z += dz * push
      }
    }
  }

  // Clamp total travel so geography survives the relaxation.
  for (const point of points) {
    const start = origin.get(point.id)!
    const dx = point.x - start.x
    const dz = point.z - start.z
    const travelled = Math.hypot(dx, dz)
    if (travelled > maxShift) {
      const scale = maxShift / travelled
      point.x = start.x + dx * scale
      point.z = start.z + dz * scale
    }
  }
}

export function layoutBuildings(buildings: Building[]): CityLayout {
  const layouts = new Map<number, BuildingLayout>()
  const placed = buildings.filter(
    (b) => b.latitude != null && b.longitude != null,
  )
  if (placed.length === 0) {
    return { layouts, radius: CITY_EXTENT / 2, coreRadius: CITY_EXTENT / 2 }
  }

  const lats = placed.map((b) => b.latitude as number)
  const lons = placed.map((b) => b.longitude as number)
  const latMid = (Math.min(...lats) + Math.max(...lats)) / 2
  const lonMid = (Math.min(...lons) + Math.max(...lons)) / 2

  // Equirectangular projection about the city centre. Longitude is scaled by
  // cos(lat) so the map is not stretched east-west.
  const cosLat = Math.cos((latMid * Math.PI) / 180)
  const metresX = placed.map((b) => ((b.longitude as number) - lonMid) * 111320 * cosLat)
  // Negated so that north points towards -Z, the usual convention.
  const metresZ = placed.map((b) => -((b.latitude as number) - latMid) * 110540)

  const spanX = Math.max(...metresX) - Math.min(...metresX)
  const spanZ = Math.max(...metresZ) - Math.min(...metresZ)
  // ONE scale for both axes: using separate scales would distort the map.
  const scale = CITY_EXTENT / Math.max(spanX, spanZ, 1)

  const points = placed.map((building, index) => ({
    id: building.id,
    x: metresX[index] * scale,
    z: metresZ[index] * scale,
    r: footprintFor(building),
  }))

  relaxOverlaps(points)

  const distances: number[] = []
  points.forEach((point, index) => {
    const building = placed[index]
    const side = point.r
    const { height, heightIsReal } = heightFor(building)
    layouts.set(building.id, {
      position: [point.x, 0, point.z],
      width: side,
      depth: side,
      height,
      heightIsReal,
    })
    distances.push(Math.hypot(point.x, point.z))
  })

  distances.sort((a, b) => a - b)
  const radius = distances[distances.length - 1] ?? CITY_EXTENT / 2
  const coreRadius =
    distances[Math.floor(distances.length * 0.85)] ?? radius

  return { layouts, radius, coreRadius }
}

/* ------------------------------------------------------ intensity colour -- */

/** Colour for a building whose intensity cannot be computed. */
export const UNKNOWN_INTENSITY_COLOR = '#64748b'

export interface IntensityScale {
  /** Quartile boundaries, in W/m2, or null when nothing is known. */
  q1: number | null
  q2: number | null
  q3: number | null
  colorFor: (intensity: number | null | undefined) => string
  /** How many buildings had a computable intensity. */
  known: number
}

const BANDS = ['#10b981', '#84cc16', '#f59e0b', '#ef4444']

/**
 * Builds the colour scale from the data actually loaded, not from constants.
 *
 * The previous thresholds (<8, 8-18, >18 W/m2) were tuned against the old
 * 20-building synthetic set. The real footprints are roughly ten times smaller,
 * which shifts intensity upwards, and the distribution is strongly right-skewed
 * (median 9.3 W/m2, maximum 77). Fixed cut-points on that distribution put
 * almost everything in one bucket. Quartiles of the live values instead
 * guarantee four visibly populated bands whatever the data does, and survive a
 * re-seed without anyone remembering to retune them.
 *
 * Buildings with no footprint get a neutral slate, NOT the "efficient" green.
 * Their intensity is unknown, and unknown must not read as good.
 */
export function buildIntensityScale(
  values: (number | null | undefined)[],
): IntensityScale {
  const known = values
    .filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
    .sort((a, b) => a - b)

  if (known.length < 4) {
    return {
      q1: null,
      q2: null,
      q3: null,
      known: known.length,
      colorFor: (intensity) =>
        intensity == null ? UNKNOWN_INTENSITY_COLOR : BANDS[1],
    }
  }

  const at = (p: number) => known[Math.min(known.length - 1, Math.floor(p * known.length))]
  const q1 = at(0.25)
  const q2 = at(0.5)
  const q3 = at(0.75)

  return {
    q1,
    q2,
    q3,
    known: known.length,
    colorFor: (intensity) => {
      if (intensity == null || !Number.isFinite(intensity)) {
        return UNKNOWN_INTENSITY_COLOR
      }
      if (intensity < q1) return BANDS[0]
      if (intensity < q2) return BANDS[1]
      if (intensity < q3) return BANDS[2]
      return BANDS[3]
    },
  }
}
