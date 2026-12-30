import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createMemoryHistory } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ArchiveView from '../ArchiveView.vue'
import { papersApi } from '../../api/papers'
import { projectsApi } from '../../api/projects'

vi.mock('../../api/papers', async () => {
  const actual = await vi.importActual<typeof import('../../api/papers')>('../../api/papers')
  return { ...actual, papersApi: { ...actual.papersApi, list: vi.fn(), setArchived: vi.fn() } }
})
vi.mock('../../api/projects', async () => {
  const actual = await vi.importActual<typeof import('../../api/projects')>('../../api/projects')
  return { ...actual, projectsApi: { ...actual.projectsApi, list: vi.fn(), setArchived: vi.fn(), downloadExport: vi.fn() } }
})

function paper(id: string) {
  return { id, filename: `卷${id}`, file_type: 'docx', status: 'done', progress: 100, archived: true, created_at: 1 }
}
function project(id: string) {
  return { id, name: `组卷${id}`, drag_with_answer: 1, answer_display_mode: 'per_question',
    paper_size: 'A4', margin_preset: 'normal', student_answer_lines: 8, archived: 1, created_at: 1, updated_at: 1 }
}

async function mountAt(tab?: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: { template: '<div/>' } }, { path: '/archive', component: ArchiveView }],
  })
  router.push(tab ? `/archive?tab=${tab}` : '/archive')
  await router.isReady()
  const wrapper = mount(ArchiveView, { global: { plugins: [router] } })
  await flushPromises()
  return { wrapper, router }
}

describe('ArchiveView', () => {
  beforeEach(() => {
    const store = new Map<string, string>()
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
      setItem: (k: string, v: string) => { store.set(k, String(v)) },
      removeItem: (k: string) => { store.delete(k) },
      clear: () => { store.clear() },
      key: (i: number) => [...store.keys()][i] ?? null,
      get length() { return store.size },
    })
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.mocked(papersApi.list).mockResolvedValue([paper('A')] as never)
    vi.mocked(projectsApi.list).mockResolvedValue([project('B')] as never)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('默认进试卷页签,拉已归档试卷', async () => {
    const { wrapper } = await mountAt()
    expect(papersApi.list).toHaveBeenCalledWith(true)
    expect(wrapper.text()).toContain('卷A')
  })

  it('?tab=projects 预选组卷页签,拉已归档组卷', async () => {
    const { wrapper } = await mountAt('projects')
    expect(projectsApi.list).toHaveBeenCalledWith(true)
    expect(wrapper.text()).toContain('组卷B')
  })

  it('搜索过滤按名字子串', async () => {
    vi.mocked(papersApi.list).mockResolvedValue([paper('A'), paper('Z')] as never)
    const { wrapper } = await mountAt()
    await wrapper.find('.av-search input').setValue('Z')
    expect(wrapper.text()).toContain('卷Z')
    expect(wrapper.text()).not.toContain('卷A')
  })

  it('组卷页签点导出调用 downloadExport', async () => {
    localStorage.removeItem('hideAnswers:B')
    vi.mocked(projectsApi.downloadExport).mockResolvedValue()
    const { wrapper } = await mountAt('projects')
    await wrapper.find('.al-export').trigger('click')
    expect(projectsApi.downloadExport).toHaveBeenCalledWith('B', '组卷B', 'pdf')
  })

  it('归档组卷导出遵循 hideAnswers 学生版设置并支持导出 Word', async () => {
    localStorage.setItem('hideAnswers:B', '1')
    vi.mocked(projectsApi.downloadExport).mockResolvedValue()
    const { wrapper } = await mountAt('projects')

    await wrapper.find('.al-export').trigger('click')
    expect(projectsApi.downloadExport).toHaveBeenCalledWith('B', '组卷B', 'pdf', true)

    await wrapper.find('.al-export-docx').trigger('click')
    expect(projectsApi.downloadExport).toHaveBeenCalledWith('B', '组卷B', 'docx', true)
    localStorage.removeItem('hideAnswers:B')
  })

  it('点恢复调用 setArchived(false) 并移出列表', async () => {
    vi.mocked(projectsApi.setArchived).mockResolvedValue(project('B') as never)
    const { wrapper } = await mountAt('projects')
    expect(wrapper.text()).toContain('组卷B')
    await wrapper.find('.al-restore').trigger('click')
    await flushPromises()
    expect(projectsApi.setArchived).toHaveBeenCalledWith('B', false)
    expect(wrapper.text()).not.toContain('组卷B')
  })

  it('返回按钮跳到 /', async () => {
    const { wrapper, router } = await mountAt()
    await wrapper.find('.av-back').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/')
  })
})
