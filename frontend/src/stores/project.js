import { defineStore } from 'pinia'

export const useProjectStore = defineStore('project', {
  state: () => ({
    currentProject: null,
  }),
  actions: {
    setCurrent(p) { this.currentProject = p },
  },
})
