import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ProjectSwitcher from '../ProjectSwitcher.vue'
import { projectsApi, type Project } from '../../api/projects'

vi.mock('../../api/projects', async () => {
  const actual = await vi.importActual<typeof import('../../api/projects')>('../../api/projects')
  return {
    ...actual,
    projectsApi: {
      ...actual.projectsApi,
      list: vi.fn(),
      blocks: vi.fn(),
      remove: vi.fn(),
      create: vi.fn(),
    },
  }
})

function project(id: string, name: string): Project {
  return {
    id, name,
    drag_with_answer: 1,
    answer_display_mode: 'per_question',
    paper_size: 'A4',
    margin_preset: 'normal',
    student_answer_lines: 8,
    archived: 0,
    created_at: 1, updated_at: 1,
  }
}

describe('ProjectSwitcher', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('挂载时拉取已持久化的项目列表（否则刷新后项目消失）', async () => {
    vi.mocked(projectsApi.list).mockResolvedValue([project('p1', '已存在的项目')])
    vi.mocked(projectsApi.blocks).mockResolvedValue({ items: [], answer_groups: [] })

    const wrapper = mount(ProjectSwitcher)
    await flushPromises()

    // 核心回归：启动必须向后端要项目列表，而不是停留在空内存态
    expect(projectsApi.list).toHaveBeenCalled()
    // 拉到的项目应进入 store，触发栏显示其名字
    expect(wrapper.text()).toContain('已存在的项目')
  })

  it('批量删除：进入选择模式 → 全选 → 删除，逐个调用后端删除', async () => {
    vi.mocked(projectsApi.list).mockResolvedValue([project('p1', '项目甲'), project('p2', '项目乙')])
    vi.mocked(projectsApi.blocks).mockResolvedValue({ items: [], answer_groups: [] })
    vi.mocked(projectsApi.remove).mockResolvedValue(undefined as never)
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)

    const wrapper = mount(ProjectSwitcher)
    await flushPromises()

    await wrapper.find('.trigger').trigger('click')          // 打开下拉
    await wrapper.find('.bulk').trigger('click')             // 进入批量删除
    await wrapper.find('.sel-all').trigger('click')          // 全选
    await wrapper.find('.bulk-del').trigger('click')         // 删除
    await flushPromises()

    expect(confirmSpy).toHaveBeenCalled()
    expect(vi.mocked(projectsApi.remove)).toHaveBeenCalledWith('p1')
    expect(vi.mocked(projectsApi.remove)).toHaveBeenCalledWith('p2')
    expect(vi.mocked(projectsApi.remove)).toHaveBeenCalledTimes(2)
    confirmSpy.mockRestore()
  })

  it('新建组卷后下拉保持打开并直接进入内联改名', async () => {
    vi.mocked(projectsApi.list).mockResolvedValue([])
    vi.mocked(projectsApi.blocks).mockResolvedValue({ items: [], answer_groups: [] })
    vi.mocked(projectsApi.create).mockResolvedValue(project('new1', '未命名组卷'))

    const wrapper = mount(ProjectSwitcher)
    await flushPromises()

    await wrapper.find('.trigger').trigger('click')   // 打开下拉
    await wrapper.find('.add').trigger('click')        // ＋新建组卷
    await flushPromises()

    // 下拉不关闭（否则用户又得重新找到该组卷改名）
    expect(wrapper.find('.dropdown').exists()).toBe(true)
    // 新组卷行直接处于内联重命名态：出现输入框且值为新组卷名
    const input = wrapper.find('.rename-input')
    expect(input.exists()).toBe(true)
    expect((input.element as HTMLInputElement).value).toBe('未命名组卷')
  })
})
