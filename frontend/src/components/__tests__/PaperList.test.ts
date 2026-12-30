import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createMemoryHistory } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import PaperList from '../PaperList.vue'
import { papersApi, type Paper } from '../../api/papers'

vi.mock('../../api/papers', async () => {
  const actual = await vi.importActual<typeof import('../../api/papers')>('../../api/papers')
  return {
    ...actual,
    papersApi: {
      ...actual.papersApi,
      list: vi.fn(),
      usage: vi.fn(),
      remove: vi.fn(),
      setArchived: vi.fn(),
    },
  }
})

function paper(id: string, filename: string, status = 'done'): Paper {
  return {
    id,
    filename,
    file_type: 'docx',
    status,
    progress: status === 'done' ? 100 : 0,
    created_at: Date.now(),
    error_message: status === 'failed' ? '解析异常' : undefined,
  }
}

async function mountList() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: PaperList },
      { path: '/archive', component: { template: '<div/>' } },
    ],
  })
  await router.push('/')
  await router.isReady()
  const wrapper = mount(PaperList, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}

describe('PaperList', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.mocked(papersApi.usage).mockResolvedValue({ project_count: 0 })
    vi.mocked(papersApi.remove).mockResolvedValue(undefined as never)
  })

  it('搜索过滤出 1 份试卷后全选并删除，仅删除可见的 1 份试卷', async () => {
    vi.mocked(papersApi.list).mockResolvedValue([
      paper('scratchpad', '散题集', 'ready'),
      paper('p1', '高数期中.docx'),
      paper('p2', '英语六级.docx'),
      paper('p3', '物理期末.docx'),
      paper('__pending__tmp', '正在上传.docx', 'uploading'),
    ])
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)

    const wrapper = mountList()
    const w = await wrapper
    await w.find('.pl-search input').setValue('物理')
    await w.findAll('.pl-foot .fbtn').find(b => b.text().includes('批量管理'))!.trigger('click')
    await w.findAll('.pl-foot .fbtn').find(b => b.text() === '全选')!.trigger('click')

    // 应仅选中过滤后可见的 1 份试卷
    expect(w.find('.head-hint').text()).toContain('选 1 份')

    await w.find('.pl-foot .fbtn.danger').trigger('click')
    await flushPromises()

    expect(confirmSpy).toHaveBeenCalled()
    expect(vi.mocked(papersApi.remove)).toHaveBeenCalledTimes(1)
    expect(vi.mocked(papersApi.remove)).toHaveBeenCalledWith('p3')
    confirmSpy.mockRestore()
  })

  it('解析失败的试卷卡片提供直接删除按钮，点击可删除该试卷', async () => {
    vi.mocked(papersApi.list).mockResolvedValue([
      paper('pf', '损坏试卷.docx', 'failed'),
    ])
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)

    const w = await mountList()
    const delBtn = w.find('.paper.failed .card-act.danger')
    expect(delBtn.exists()).toBe(true)

    await delBtn.trigger('click')
    await flushPromises()

    expect(confirmSpy).toHaveBeenCalled()
    expect(vi.mocked(papersApi.remove)).toHaveBeenCalledTimes(1)
    expect(vi.mocked(papersApi.remove)).toHaveBeenCalledWith('pf')
    confirmSpy.mockRestore()
  })

  it('papersApi 不再保留悬空的 retry 死方法', () => {
    expect('retry' in papersApi).toBe(false)
  })
})
