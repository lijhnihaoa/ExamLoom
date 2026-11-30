import { defineStore, acceptHMRUpdate } from 'pinia'
import {
  projectsApi, type Project, type ProjectBlockRow, type AnswerGroup,
} from '../api/projects'

export const useProjects = defineStore('projects', {
  state: () => ({
    projects: [] as Project[],
    currentId: null as string | null,
    canvasRows: [] as ProjectBlockRow[],
    answerGroups: [] as AnswerGroup[],
    pendingEditId: null as string | null,
    // 组卷区"隐藏答案"开关；同时作为导出对话框的初始值,实现联动
    hideAnswers: false,
  }),
  getters: {
    current(state): Project | null {
      return state.projects.find(p => p.id === state.currentId) || null
    },
  },
  actions: {
    async refresh() {
      this.projects = await projectsApi.list()  // 默认只取未归档(活跃)组卷
      if (!this.currentId && this.projects.length) {
        await this.select(this.projects[0].id)
      }
    },
    async select(id: string) {
      this.currentId = id
      // per-project 持久化的"隐藏答案"开关
      this.hideAnswers = localStorage.getItem(`hideAnswers:${id}`) === '1'
      const resp = await projectsApi.blocks(id)
      this.canvasRows = resp.items
      this.answerGroups = resp.answer_groups
    },
    setHideAnswers(v: boolean) {
      this.hideAnswers = v
      if (this.currentId) {
        localStorage.setItem(`hideAnswers:${this.currentId}`, v ? '1' : '0')
      }
    },
    async create(name: string) {
      const p = await projectsApi.create(name)
      this.projects.unshift(p)
      this.pendingEditId = p.id
    },
    async rename(id: string, name: string) {
      const updated = await projectsApi.patch(id, { name })
      const i = this.projects.findIndex(p => p.id === id)
      if (i >= 0) this.projects[i] = updated
    },
    async remove(id: string) {
      await projectsApi.remove(id)
      this.projects = this.projects.filter(p => p.id !== id)
      if (this.currentId === id) {
        this.currentId = null
        this.canvasRows = []
        this.answerGroups = []
      }
      if (this.pendingEditId === id) this.pendingEditId = null
    },
    // 归档:从下拉(活跃列表)收起,拼装关系仍在→归档组卷仍可导出。乐观移出本地列表。
    async archive(id: string) {
      await projectsApi.setArchived(id, true)
      this.projects = this.projects.filter(p => p.id !== id)
      if (this.currentId === id) {
        this.currentId = null
        this.canvasRows = []
        this.answerGroups = []
      }
      if (this.pendingEditId === id) this.pendingEditId = null
    },
    // 恢复:从已归档调回活跃列表。后端返回该 project,插回并按 created_at desc 排序。
    async unarchive(id: string): Promise<Project> {
      const p = await projectsApi.setArchived(id, false)
      this.projects = [p, ...this.projects.filter(x => x.id !== p.id)]
        .sort((a, b) => b.created_at - a.created_at)
      return p
    },
    async patch(body: Partial<Project>) {
      if (!this.currentId) return
      const updated = await projectsApi.patch(this.currentId, body)
      const i = this.projects.findIndex(p => p.id === updated.id)
      if (i >= 0) this.projects[i] = updated
    },
    async addBlock(blockId: string, withAnswer: boolean) {
      if (!this.currentId) return
      const inserted = await projectsApi.addBlock(this.currentId!, blockId, withAnswer)
      this.canvasRows = [...this.canvasRows, ...inserted]
      // 重拉 answer_groups 以覆盖新 paper
      const resp = await projectsApi.blocks(this.currentId!)
      this.answerGroups = resp.answer_groups
    },
    async addBlocks(blockIds: string[], withAnswer: boolean) {
      if (!this.currentId || !blockIds.length) return
      const inserted = await projectsApi.addBlocksBatch(this.currentId!, blockIds, withAnswer)
      this.canvasRows = [...this.canvasRows, ...inserted]
      // 重拉 answer_groups 以覆盖新 paper
      const resp = await projectsApi.blocks(this.currentId!)
      this.answerGroups = resp.answer_groups
    },
    async addBlockAt(blockId: string, withAnswer: boolean, index: number) {
      if (!this.currentId) return
      const inserted = await projectsApi.addBlock(this.currentId!, blockId, withAnswer)
      const before = this.canvasRows.slice(0, index)
      const after = this.canvasRows.slice(index)
      this.canvasRows = [...before, ...inserted, ...after]
      // 同步顺序到后端 + 拉 answer_groups
      await projectsApi.reorder(this.currentId!, this.canvasRows.map(r => r.id))
      const resp = await projectsApi.blocks(this.currentId!)
      this.answerGroups = resp.answer_groups
    },
    async removeBlock(pbId: string) {
      if (!this.currentId) return
      await projectsApi.removeBlock(this.currentId, pbId)
      this.canvasRows = this.canvasRows.filter(r => r.id !== pbId)
    },
    async reorder(newOrder: string[]) {
      if (!this.currentId) return
      await projectsApi.reorder(this.currentId, newOrder)
      const map = new Map(this.canvasRows.map(r => [r.id, r]))
      this.canvasRows = newOrder.map(id => map.get(id)!).filter(Boolean)
    },
  },
})

if (import.meta.hot) {
  import.meta.hot.accept(acceptHMRUpdate(useProjects, import.meta.hot))
}
