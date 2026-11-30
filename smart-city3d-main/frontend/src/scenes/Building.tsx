import { useRef, useMemo } from 'react'
import { Mesh, Color } from 'three'
import { useFrame } from '@react-three/fiber'
import { RoundedBox } from '@react-three/drei'
import type { Building as BuildingData } from '../types/api'
import type { BuildingLayout } from '../utils/layout'

/** Pointer travel (px) above which a press counts as a camera drag, not a click. */
const DRAG_THRESHOLD_PX = 5

interface BuildingProps {
  building: BuildingData
  layout: BuildingLayout
  /** Energy-intensity colour, already resolved by the city's quartile scale. */
  color: string
  isSelected: boolean
  isHovered: boolean
  onSelect: (id: number) => void
  onHover: (id: number | null) => void
}

export default function Building({
  building,
  layout,
  color,
  isSelected,
  isHovered,
  onSelect,
  onHover,
}: BuildingProps) {
  const meshRef = useRef<Mesh>(null!)
  const pointerDownAt = useRef<{ x: number; y: number } | null>(null)

  // Selection and hover must look different: selection is a persistent state
  // the side panel reflects, hover is transient feedback under the cursor.
  //   selected -> amber, strongly lit
  //   hovered  -> pale blue, softly lit
  //   neither  -> energy-intensity colour
  const { baseColor, emissiveColor, emissiveIntensity } = useMemo(() => {
    if (isSelected) {
      return {
        baseColor: '#fbbf24',
        emissiveColor: new Color('#fbbf24').multiplyScalar(0.6),
        emissiveIntensity: 0.55,
      }
    }
    if (isHovered) {
      return {
        baseColor: '#bfdbfe',
        emissiveColor: new Color('#93c5fd').multiplyScalar(0.35),
        emissiveIntensity: 0.3,
      }
    }
    return {
      baseColor: color,
      emissiveColor: new Color(color).multiplyScalar(0.14),
      emissiveIntensity: 0.14,
    }
  }, [color, isSelected, isHovered])

  // Only the selected building pulses, which makes it findable at a glance in a
  // 491-building city even after the camera has moved. Hover stays static so
  // the two states differ by motion as well as colour. Nothing animates by
  // "energy": animating consumption would imply live data the backend does not
  // serve.
  useFrame((state) => {
    if (!meshRef.current) return
    meshRef.current.scale.y = isSelected
      ? Math.sin(state.clock.elapsedTime * 3) * 0.02 + 1
      : 1
  })

  return (
    <group position={layout.position}>
      {/* Ground marker for the selected building. Additive only — the
          building geometry itself is untouched. */}
      {isSelected && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.05, 0]}>
          <ringGeometry args={[layout.width * 0.85, layout.width * 1.15, 40]} />
          <meshBasicMaterial color="#fbbf24" transparent opacity={0.8} />
        </mesh>
      )}

      {/*
        position y = height/2 stands the building ON the ground. A box is
        centred on its own origin, so without this it spans -h/2..+h/2 and
        half of every building sits below the ground plane.

        The pointer handlers live directly on this mesh. They used to sit on a
        second, invisible box that had to be kept in sync with this one; with
        491 buildings that doubled the object count for no benefit, and the
        shapes are identical anyway.
      */}
      <RoundedBox
        ref={meshRef}
        position={[0, layout.height / 2, 0]}
        args={[layout.width, layout.height, layout.depth]}
        radius={0.12}
        smoothness={2}
        castShadow
        receiveShadow
        onPointerDown={(e) => {
          pointerDownAt.current = { x: e.clientX, y: e.clientY }
        }}
        onClick={(e) => {
          e.stopPropagation()
          // OrbitControls also uses the left button, and three.js fires click
          // on release regardless of how far the pointer travelled. Treat a
          // press that moved more than a few pixels as a camera drag, not a
          // selection, so rotating the view no longer changes the selection.
          const down = pointerDownAt.current
          pointerDownAt.current = null
          if (down) {
            const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y)
            if (moved > DRAG_THRESHOLD_PX) return
          }
          onSelect(building.id)
        }}
        onPointerOver={(e) => {
          e.stopPropagation()
          document.body.style.cursor = 'pointer'
          onHover(building.id)
        }}
        onPointerOut={(e) => {
          e.stopPropagation()
          document.body.style.cursor = 'auto'
          onHover(null)
        }}
      >
        <meshStandardMaterial
          color={baseColor}
          emissive={emissiveColor}
          emissiveIntensity={emissiveIntensity}
          metalness={0.25}
          roughness={0.65}
        />
      </RoundedBox>
    </group>
  )
}
