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
      addBlocksBatch: vi.fn(),
      blocks: vi.fn(),
      setArchived: vi.fn(),
    },
  }
})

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
