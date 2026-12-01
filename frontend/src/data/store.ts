import { create } from 'zustand'

/**
 * UI state only.
 *
 * All city data now comes from the backend through `services/api.ts` and is
 * held by the component that requests it. Nothing is generated here: the
 * previous version of this file created 100 random buildings, random sensor
 * readings and fabricated "AI recommendations", all of which have been
 * removed in favour of the real API.
 *
 * Only the selected/hovered building ids live in the store, because the 3D
 * scene and the side panels both need them. API payloads are deliberately not
 * stored globally — each panel fetches what it needs.
 */
export interface CityUiStore {
  selectedBuildingId: number | null
  hoveredBuildingId: number | null
  setSelectedBuildingId: (id: number | null) => void
  setHoveredBuildingId: (id: number | null) => void
}

export const useStore = create<CityUiStore>((set) => ({
  selectedBuildingId: null,
  hoveredBuildingId: null,
  setSelectedBuildingId: (id) => set({ selectedBuildingId: id }),
  setHoveredBuildingId: (id) => set({ hoveredBuildingId: id }),
}))
