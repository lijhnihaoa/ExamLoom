import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useProjects } from '../projects'
import { projectsApi, type Project, type ProjectBlockRow } from '../../api/projects'

vi.mock('../../api/projects', async () => {
  const actual = await vi.importActual<typeof import('../../api/projects')>('../../api/projects')
  return {
    ...actual,
    projectsApi: {
      ...actual.projectsApi,
      addBlock: vi.fn(),
      addBlocksBatch: vi.fn(),
      blocks: vi.fn(),
      removeBlock: vi.fn(),
      reorder: vi.fn(),
      patch: vi.fn(),
      setArchived: vi.fn(),
    },
  }
})

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(r => { resolve = r })
  return { promise, resolve }
}

function proj(id: string, created_at: number, overrides: Partial<Project> = {}): Project {
  return {
    id, name: id, drag_with_answer: 1, answer_display_mode: 'per_question',
    paper_size: 'A4', margin_preset: 'normal', student_answer_lines: 8,
    archived: 0, created_at, updated_at: created_at, ...overrides,
  }
}

function row(id: string, blockId: string): ProjectBlockRow {
  return {
    id, project_id: 'proj1', block_id: blockId, slot: 'question', sort_order: 100,
    block: {
      id: blockId, paper_id: 'paper1', region: 'question', type: 'structured',
      original_number: 1, paired_block_id: null, content_text: blockId,
      image_path: null,
    },
  }
}

describe('projects store · addBlocks (批量)', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('把后端返回的多行追加到 canvasRows 并刷新 answer_groups', async () => {
    const store = useProjects()
    store.currentId = 'proj1'
    store.canvasRows = [row('pb0', 'b0')]
    vi.mocked(projectsApi.addBlocksBatch).mockResolvedValue([
      row('pb1', 'b1'), row('pb2', 'b2'),
    ])
    vi.mocked(projectsApi.blocks).mockResolvedValue({ items: [], answer_groups: [] })

    await store.addBlocks(['b1', 'b2'], false)

    expect(projectsApi.addBlocksBatch).toHaveBeenCalledWith('proj1', ['b1', 'b2'], false)
    expect(store.canvasRows.map(r => r.id)).toEqual(['pb0', 'pb1', 'pb2'])
    expect(projectsApi.blocks).toHaveBeenCalledWith('proj1')
  })

  it('无当前项目或空列表时不发请求', async () => {
    const store = useProjects()
    store.currentId = null
    await store.addBlocks(['b1'], false)
    expect(projectsApi.addBlocksBatch).not.toHaveBeenCalled()

    store.currentId = 'proj1'
    await store.addBlocks([], false)
    expect(projectsApi.addBlocksBatch).not.toHaveBeenCalled()
  })
})

describe('projects store · 归档', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('archive 乐观移出活跃列表', async () => {
    const store = useProjects()
    store.projects = [proj('p1', 100), proj('p2', 200)]
    vi.mocked(projectsApi.setArchived).mockResolvedValue(proj('p1', 100, { archived: 1 }))

    await store.archive('p1')

    expect(projectsApi.setArchived).toHaveBeenCalledWith('p1', true)
    expect(store.projects.map(p => p.id)).toEqual(['p2'])
  })

  it('archive 当前选中组卷时清空 currentId 与画布', async () => {
    const store = useProjects()
    store.projects = [proj('p1', 100)]
    store.currentId = 'p1'
    store.canvasRows = [row('pb0', 'b0')]
    store.answerGroups = [{ block_id: 'b', paper_id: 'pa', answer_items: [] }]
    vi.mocked(projectsApi.setArchived).mockResolvedValue(proj('p1', 100, { archived: 1 }))

    await store.archive('p1')

    expect(store.currentId).toBeNull()
    expect(store.canvasRows).toEqual([])
    expect(store.answerGroups).toEqual([])
  })

  it('unarchive 插回活跃列表并按 created_at desc 排序', async () => {
    const store = useProjects()
    store.projects = [proj('p3', 300), proj('p1', 100)]
    vi.mocked(projectsApi.setArchived).mockResolvedValue(proj('p2', 200, { archived: 0 }))

    const restored = await store.unarchive('p2')

    expect(projectsApi.setArchived).toHaveBeenCalledWith('p2', false)
    expect(restored.id).toBe('p2')
    // 200 介于 300 与 100 之间 → 排在中间
    expect(store.projects.map(p => p.id)).toEqual(['p3', 'p2', 'p1'])
  })
})

describe('projects store · 竞态防护与跨Store同步', () => {
  const memStorage = new Map<string, string>()

  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    memStorage.clear()
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => memStorage.get(k) ?? null,
      setItem: (k: string, v: string) => { memStorage.set(k, v) },
      removeItem: (k: string) => { memStorage.delete(k) },
      clear: () => { memStorage.clear() },
    })
  })

  it('快速切换 select(proj-a) -> select(proj-b) 时丢弃滞后的 proj-a 响应', async () => {
    const reqA = deferred<{ items: ProjectBlockRow[]; answer_groups: any[] }>()
    const reqB = deferred<{ items: ProjectBlockRow[]; answer_groups: any[] }>()
    vi.mocked(projectsApi.blocks)
      .mockReturnValueOnce(reqA.promise)
      .mockReturnValueOnce(reqB.promise)

    const store = useProjects()
    const pA = store.select('proj-a')
    const pB = store.select('proj-b')

    reqB.resolve({ items: [row('pb-b', 'bb')], answer_groups: [{ block_id: 'ag-b', paper_id: 'pb', answer_items: [] }] })
    await pB
    reqA.resolve({ items: [row('pb-a', 'ba')], answer_groups: [{ block_id: 'ag-a', paper_id: 'pa', answer_items: [] }] })
    await pA

    expect(store.currentId).toBe('proj-b')
    expect(store.canvasRows.map(r => r.id)).toEqual(['pb-b'])
    expect(store.answerGroups.map(g => g.block_id)).toEqual(['ag-b'])
  })

  it('reloadCurrentBlocks 刷新当前组卷移除已被级联删除的幽灵题块', async () => {
    const store = useProjects()
    store.currentId = 'proj-a'
    store.canvasRows = [row('pb1', 'b1'), row('pb2', 'b2')]
    store.answerGroups = [
      { block_id: 'ag1', paper_id: 'paper-deleted', answer_items: [] },
    ]
    vi.mocked(projectsApi.blocks).mockResolvedValue({
      items: [row('pb2', 'b2')],
      answer_groups: [],
    })

    await store.reloadCurrentBlocks()

    expect(projectsApi.blocks).toHaveBeenCalledWith('proj-a')
    expect(store.canvasRows.map(r => r.id)).toEqual(['pb2'])
    expect(store.answerGroups).toEqual([])
  })

  it('addBlock/removeBlock/reorder 锁定发起时的 pid，切换组卷后不串写', async () => {
    const addReq = deferred<ProjectBlockRow[]>()
    const rmReq = deferred<unknown>()
    const reorderReq = deferred<{ ok: boolean }>()
    vi.mocked(projectsApi.addBlock).mockReturnValueOnce(addReq.promise)
    vi.mocked(projectsApi.removeBlock).mockReturnValueOnce(rmReq.promise as any)
    vi.mocked(projectsApi.reorder).mockReturnValueOnce(reorderReq.promise)

    const store = useProjects()
    store.currentId = 'proj-a'
    store.canvasRows = [row('pb-a1', 'ba1'), row('pb-a2', 'ba2')]

    const pAdd = store.addBlock('ba3', false)
    const pRm = store.removeBlock('pb-a1')
    const pReorder = store.reorder(['pb-a2', 'pb-a1'])

    // 请求在途时切换到 proj-b
    store.currentId = 'proj-b'
    store.canvasRows = [row('pb-b1', 'bb1')]

    addReq.resolve([row('pb-a3', 'ba3')])
    rmReq.resolve({})
    reorderReq.resolve({ ok: true })
    await Promise.all([pAdd, pRm, pReorder])

    expect(projectsApi.addBlock).toHaveBeenCalledWith('proj-a', 'ba3', false)
    expect(projectsApi.removeBlock).toHaveBeenCalledWith('proj-a', 'pb-a1')
    expect(projectsApi.reorder).toHaveBeenCalledWith('proj-a', ['pb-a2', 'pb-a1'])
    expect(projectsApi.blocks).not.toHaveBeenCalled()
    expect(store.currentId).toBe('proj-b')
    expect(store.canvasRows.map(r => r.id)).toEqual(['pb-b1'])
  })

  it('addBlockAt 的 reorder 失败时回滚 canvasRows 并抛出错误', async () => {
    const store = useProjects()
    store.currentId = 'proj1'
    store.canvasRows = [row('pb1', 'b1')]
    vi.mocked(projectsApi.addBlock).mockResolvedValue([row('pb2', 'b2')])
    vi.mocked(projectsApi.reorder).mockRejectedValue(new Error('reorder failed'))

    await expect(store.addBlockAt('b2', false, 0)).rejects.toThrow('reorder failed')
    expect(store.canvasRows.map(r => r.id)).toEqual(['pb1'])
  })
})
