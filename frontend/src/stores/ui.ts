import { defineStore, acceptHMRUpdate } from 'pinia'

export const useUI = defineStore('ui', {
  state: () => ({
    paperListSelecting: false,
  }),
  getters: {
    anyListSelecting(state): boolean {
      return state.paperListSelecting
    },
  },
})

if (import.meta.hot) {
  import.meta.hot.accept(acceptHMRUpdate(useUI, import.meta.hot))
}
