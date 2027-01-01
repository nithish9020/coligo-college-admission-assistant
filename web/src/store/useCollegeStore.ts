import { create } from 'zustand'

type CollegeState = {
  collegeId: number | null
  setCollegeId: (id: number | null) => void
}

export const useCollegeStore = create<CollegeState>((set) => ({
  collegeId: null,
  setCollegeId: (collegeId) => set({ collegeId })
}))
