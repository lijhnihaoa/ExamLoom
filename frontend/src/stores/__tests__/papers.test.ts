import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { usePapers } from '../papers'
import { papersApi, type Block, type Paper } from '../../api/papers'

vi.mock('../../api/papers', async () => {
  const actual = await vi.importActual<typeof import('../../api/papers')>('../../api/papers')
  return {
    ...actual,
    papersApi: {
      ...actual.papersApi,
      blocks: vi.fn(),
      setArchived: vi.fn(),
    },
  }
})

function block(id: string, paperId: string, overrides: Partial<Block> = {}): Block {
  return {
    id,
    paper_id: paperId,
    region: 'question',
    type: 'structured',
    original_number: 1,
    order_in_region: 1,
    content_text: id,
    image_path: null,
    confidence: 1,
    formulas_meta: [],
    tables_meta: [],
    answer_items: [],
    ...overrides,
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(r => { resolve = r })
  return { promise, resolve }
}

type Listener = (event: MessageEvent) => void

class FakeEventSource {
  static instances: FakeEventSource[] = []
  listeners: Record<string, Listener[]> = {}
  closed = false
  url: string

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  addEventListener(event: string, listener: Listener) {
    this.listeners[event] = [...(this.listeners[event] || []), listener]
  }

  close() {
    this.closed = true
  }

  emit(event: string, data: unknown) {
    for (const listener of this.listeners[event] || []) {
      listener(new MessageEvent(event, { data: JSON.stringify(data) }))
    }
  }
}

describe('papers store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    FakeEventSource.instances = []
    vi.stubGlobal('EventSource', FakeEventSource)
  })

  it('ignores stale block responses when switching papers quickly', async () => {
    const first = deferred<Block[]>()
    const second = deferred<Block[]>()
    vi.mocked(papersApi.blocks)
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise)
    const store = usePapers()

    const p1 = store.select('paper-a')
    const p2 = store.select('paper-b')
    second.resolve([block('block-b', 'paper-b')])
    await p2
    first.resolve([block('block-a', 'paper-a')])
    await p1

    expect(store.selectedId).toBe('paper-b')
    expect(store.blocks.map(b => b.id)).toEqual(['block-b'])
  })

  it('loads blocks for selected paper when preview_ready arrives', async () => {
    vi.mocked(papersApi.blocks).mockResolvedValue([block('block-a', 'paper-a')])
    const store = usePapers()
    store.papers = [{ id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'queued', progress: 0 } as Paper]
    store.selectedId = 'paper-a'

    store.subscribeOne('paper-a')
    FakeEventSource.instances[0].emit('preview_ready', {
      stage: 'preview_ready',
      progress: 88,
      warning: null,
    })
    await Promise.resolve()

    expect(store.papers[0].status).toBe('preview_ready')
    expect(papersApi.blocks).toHaveBeenCalledWith('paper-a', 'question')
    expect(store.blocks.map(b => b.id)).toEqual(['block-a'])
  })

  it('records partial_ready stage from preview_ready event', async () => {
    vi.mocked(papersApi.blocks).mockResolvedValue([])
    const store = usePapers()
    store.papers = [{ id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'queued', progress: 0 } as Paper]
    store.selectedId = 'paper-a'

    store.subscribeOne('paper-a')
    FakeEventSource.instances[0].emit('preview_ready', {
      stage: 'partial_ready',
      progress: 88,
      warning: 'media_failure',
    })
    await Promise.resolve()

    expect(store.papers[0].status).toBe('partial_ready')
    expect(store.papers[0].stage_message).toBe('partial_ready')
  })

  it('reloads selected paper blocks when media_ready arrives', async () => {
    vi.mocked(papersApi.blocks).mockResolvedValue([block('block-ready', 'paper-a')])
    const store = usePapers()
    store.papers = [{ id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'preview_ready', progress: 88 } as Paper]
    store.selectedId = 'paper-a'
    // 预置已有的 blocks 数组，模拟 structure_ready 已经填充
    const existing = block('block-ready', 'paper-a', { media_status: 'pending', missing_media_count: 2 })
    store.blocks = [existing]

    store.subscribeOne('paper-a')
    FakeEventSource.instances[0].emit('media_ready', {
      stage: 'media_ready',
      progress: 98,
    })
    await Promise.resolve()
    await Promise.resolve()

    expect(store.papers[0].status).toBe('media_ready')
    expect(papersApi.blocks).toHaveBeenCalledWith('paper-a', 'question')
    expect(store.blocks.map(b => b.id)).toEqual(['block-ready'])
  })

  it('loads blocks on structure_ready when displayable=true', async () => {
    vi.mocked(papersApi.blocks).mockResolvedValue([block('block-a', 'paper-a')])
    const store = usePapers()
    store.papers = [{ id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'splitting', progress: 50 } as Paper]
    store.selectedId = 'paper-a'

    store.subscribeOne('paper-a')
    FakeEventSource.instances[0].emit('structure_ready', {
      progress: 78,
      displayable: true,
    })
    await Promise.resolve()

    expect(store.papers[0].status).toBe('structure_ready')
    expect(store.papers[0].stage_message).toBe('structure_ready')
    expect(papersApi.blocks).toHaveBeenCalledWith('paper-a', 'question')
    expect(store.blocks.map(b => b.id)).toEqual(['block-a'])
  })

  it('does not load blocks on structure_ready when displayable=false', async () => {
    vi.mocked(papersApi.blocks).mockResolvedValue([block('block-a', 'paper-a')])
    const store = usePapers()
    store.papers = [{ id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'splitting', progress: 50 } as Paper]
    store.selectedId = 'paper-a'

    store.subscribeOne('paper-a')
    FakeEventSource.instances[0].emit('structure_ready', {
      progress: 78,
      displayable: false,
    })
    await Promise.resolve()

    expect(store.papers[0].status).toBe('structure_ready')
    expect(papersApi.blocks).not.toHaveBeenCalled()
    expect(store.blocks).toEqual([])
  })

  it('patches media_status for ready_block_ids on preview_ready without calling blocks API', async () => {
    const store = usePapers()
    store.papers = [{ id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'structure_ready', progress: 78 } as Paper]
    store.selectedId = 'paper-a'
    // 预置三个 block，全是 pending
    store.blocks = [
      block('b1', 'paper-a', { media_status: 'pending', missing_media_count: 3 }),
      block('b2', 'paper-a', { media_status: 'pending', missing_media_count: 2 }),
      block('b3', 'paper-a', { media_status: 'pending', missing_media_count: 1 }),
    ]

    store.subscribeOne('paper-a')
    FakeEventSource.instances[0].emit('preview_ready', {
      stage: 'preview_ready',
      progress: 88,
      ready_block_ids: ['b1', 'b2'],
    })
    await Promise.resolve()

    expect(papersApi.blocks).not.toHaveBeenCalled()
    expect(store.blocks[0].media_status).toBe('ready')
    expect(store.blocks[0].missing_media_count).toBe(0)
    expect(store.blocks[1].media_status).toBe('ready')
    expect(store.blocks[1].missing_media_count).toBe(0)
    // b3 未在 ready_block_ids 中，不应被修改
    expect(store.blocks[2].media_status).toBe('pending')
    expect(store.blocks[2].missing_media_count).toBe(1)
  })

  it('falls back to loadBlocks on preview_ready SSE replay (no ready_block_ids, empty blocks)', async () => {
    vi.mocked(papersApi.blocks).mockResolvedValue([block('block-a', 'paper-a')])
    const store = usePapers()
    store.papers = [{ id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'queued', progress: 0 } as Paper]
    store.selectedId = 'paper-a'
    // blocks 为空，模拟前端晚到
    store.blocks = []

    store.subscribeOne('paper-a')
    FakeEventSource.instances[0].emit('preview_ready', {
      stage: 'preview_ready',
      progress: 88,
      // 无 ready_block_ids
    })
    await Promise.resolve()

    expect(papersApi.blocks).toHaveBeenCalledWith('paper-a', 'question')
    expect(store.blocks.map(b => b.id)).toEqual(['block-a'])
  })

  it('preserves blocks array instance on media_ready silent reload + merge', async () => {
    const store = usePapers()
    store.papers = [{ id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'preview_ready', progress: 88 } as Paper]
    store.selectedId = 'paper-a'
    const initialBlocks = [
      block('b1', 'paper-a', { media_status: 'partial', missing_media_count: 1 }),
      block('b2', 'paper-a', { media_status: 'pending', missing_media_count: 2 }),
    ]
    store.blocks = initialBlocks
    const arrayRef = store.blocks
    vi.mocked(papersApi.blocks).mockResolvedValue([
      block('b1', 'paper-a', { media_status: 'ready', missing_media_count: 0 }),
      block('b2', 'paper-a', { media_status: 'ready', missing_media_count: 0 }),
    ])

    store.subscribeOne('paper-a')
    FakeEventSource.instances[0].emit('media_ready', {
      stage: 'media_ready',
      progress: 98,
    })
    await Promise.resolve()
    await Promise.resolve()

    // 保留原数组实例（同长度，不整体替换）
    expect(store.blocks).toBe(arrayRef)
    expect(store.blocks[0].media_status).toBe('ready')
    expect(store.blocks[0].missing_media_count).toBe(0)
    expect(store.blocks[1].media_status).toBe('ready')
    expect(store.blocks[1].missing_media_count).toBe(0)
  })

  it('uses blocksCache for instant display when re-selecting a paper', async () => {
    vi.useFakeTimers()
    try {
      vi.mocked(papersApi.blocks).mockResolvedValue([block('block-a', 'paper-a')])
      const store = usePapers()

      // 第一次 select：拉接口，写缓存
      await store.select('paper-a')
      expect(papersApi.blocks).toHaveBeenCalledTimes(1)
      expect(store.blocks.map(b => b.id)).toEqual(['block-a'])

      // 切到另一份
      vi.mocked(papersApi.blocks).mockResolvedValue([block('block-b', 'paper-b')])
      await store.select('paper-b')
      expect(papersApi.blocks).toHaveBeenCalledTimes(2)

      // 切回 paper-a：命中缓存，立即填回 blocks。silent refresh 现在延后到 1.5s 后，
      // 避免与 SSE preview_ready 已 patch 的 media_status 抢回写。
      vi.mocked(papersApi.blocks).mockResolvedValue([block('block-a', 'paper-a')])
      const callsBefore = vi.mocked(papersApi.blocks).mock.calls.length
      await store.select('paper-a')
      // select 同步部分：blocks 被缓存填回
      expect(store.blocks.map(b => b.id)).toEqual(['block-a'])
      // 立即不触发 silent refresh（延后中）
      await Promise.resolve()
      expect(vi.mocked(papersApi.blocks).mock.calls.length).toBe(callsBefore)
      // 时间推进越过延后窗口，silent refresh 触发一次
      await vi.advanceTimersByTimeAsync(1600)
      expect(vi.mocked(papersApi.blocks).mock.calls.length).toBe(callsBefore + 1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('retries initial refresh after a transient network error instead of leaving the list empty', async () => {
    vi.useFakeTimers()
    try {
      const store = usePapers()
      vi.spyOn(papersApi, 'list')
        .mockRejectedValueOnce(new Error('Network Error'))
        .mockResolvedValueOnce([
          { id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'done', progress: 100 } as Paper,
        ])

      // 首次加载请求失败（如后端 --reload 重启窗口）：不抛出，列表暂时保持为空
      await store.refresh()
      expect(store.papers).toEqual([])

      // 到达重试窗口：自动重试并成功填充列表，无需手动刷新页面
      await vi.advanceTimersByTimeAsync(1600)
      expect(store.papers.map(p => p.id)).toEqual(['paper-a'])
    } finally {
      vi.useRealTimers()
    }
  })

  it('debounces silent refresh across rapid paper switches', async () => {
    vi.useFakeTimers()
    try {
      vi.mocked(papersApi.blocks).mockResolvedValue([block('block-a', 'paper-a')])
      const store = usePapers()
      // 预热两份卷的 cache
      await store.select('paper-a')
      vi.mocked(papersApi.blocks).mockResolvedValue([block('block-b', 'paper-b')])
      await store.select('paper-b')

      const callsBefore = vi.mocked(papersApi.blocks).mock.calls.length
      // 快速来回切换：cache 命中，每次调度一个延后 timer 替换前一个
      await store.select('paper-a')
      await vi.advanceTimersByTimeAsync(500)
      await store.select('paper-b')
      await vi.advanceTimersByTimeAsync(500)
      await store.select('paper-a')
      // 切换期间没有任何 silent refresh 落地
      expect(vi.mocked(papersApi.blocks).mock.calls.length).toBe(callsBefore)
      // 等延后窗口过去 —— 只有最后一个 timer 触发一次
      await vi.advanceTimersByTimeAsync(1600)
      expect(vi.mocked(papersApi.blocks).mock.calls.length).toBe(callsBefore + 1)
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('papers store · 归档', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('unarchive 把试卷插回活跃列表(散题集恒置顶)', async () => {
    const store = usePapers()
    store.papers = [
      { id: 'scratchpad', filename: '散题集', file_type: 'scratchpad', status: 'ready', progress: 100 } as Paper,
    ]
    vi.mocked(papersApi.setArchived).mockResolvedValue(
      { id: 'p1', filename: 'a.docx', file_type: 'docx', status: 'done', progress: 100, archived: false, created_at: 5 } as Paper,
    )

    const restored = await store.unarchive('p1')

    expect(papersApi.setArchived).toHaveBeenCalledWith('p1', false)
    expect(restored.id).toBe('p1')
    // 散题集仍置顶，恢复项在其后
    expect(store.papers.map(p => p.id)).toEqual(['scratchpad', 'p1'])
  })

  it('archive 清理该卷缓存、silentRefreshTimer 并重评估轮询状态', async () => {
    vi.useFakeTimers()
    try {
      const store = usePapers()
      store.papers = [
        { id: 'p1', filename: 'a.docx', file_type: 'docx', status: 'splitting', progress: 30 } as Paper,
      ]
      store.selectedId = 'p1'
      store.blocks = [block('b1', 'p1')]
      store.blocksCache.set('p1:question', [block('b1', 'p1')])
      store.blocksCache.set('p1:answer', [block('a1', 'p1')])
      store.blocksCache.set('p2:question', [block('b2', 'p2')])
      store.ensurePapersPoll()
      expect(store.papersPollTimer).not.toBeNull()
      store.scheduleSilentRefresh()
      expect(store.silentRefreshTimer).not.toBeNull()

      vi.mocked(papersApi.setArchived).mockResolvedValue(
        { id: 'p1', filename: 'a.docx', file_type: 'docx', status: 'splitting', progress: 30, archived: true } as Paper,
      )

      await store.archive('p1')

      expect(store.selectedId).toBeNull()
      expect(store.blocks).toEqual([])
      expect(store.blocksCache.has('p1:question')).toBe(false)
      expect(store.blocksCache.has('p1:answer')).toBe(false)
      expect(store.blocksCache.has('p2:question')).toBe(true)
      expect(store.silentRefreshTimer).toBeNull()
      expect(store.papersPollTimer).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('papers store · SSE 自愈与竞态防护', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    FakeEventSource.instances = []
    vi.stubGlobal('EventSource', FakeEventSource)
  })

  it('SSE error 后关闭失效连接，轮询接管同步为 done 并加载题块、停止轮询', async () => {
    vi.useFakeTimers()
    try {
      const store = usePapers()
      store.papers = [
        { id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'splitting', progress: 40 } as Paper,
      ]
      store.selectedId = 'paper-a'
      store.subscribeOne('paper-a')
      const es = FakeEventSource.instances[0]
      expect(store.currentSubPid).toBe('paper-a')

      // 触发 SSE 断开错误
      es.emit('error', {})

      expect(es.closed).toBe(true)
      expect(store.currentSub).toBeNull()
      expect(store.currentSubPid).toBeNull()
      expect(store.papersPollTimer).not.toBeNull()

      vi.spyOn(papersApi, 'list').mockResolvedValue([
        { id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'done', progress: 100 } as Paper,
      ])
      vi.mocked(papersApi.blocks).mockResolvedValue([block('b1', 'paper-a')])

      await store.pollPapersList()
      await Promise.resolve()
      await Promise.resolve()

      expect(store.papers[0].status).toBe('done')
      expect(store.papers[0].progress).toBe(100)
      expect(papersApi.blocks).toHaveBeenCalledWith('paper-a', 'question')
      expect(store.blocks.map(b => b.id)).toEqual(['b1'])
      expect(store.papersPollTimer).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })

  it('在途的 silentReloadAndMerge 返回晚于新的 loadBlocks 时不覆盖新列表', async () => {
    const silentReq = deferred<Block[]>()
    const freshReq = deferred<Block[]>()
    vi.mocked(papersApi.blocks)
      .mockReturnValueOnce(silentReq.promise)
      .mockReturnValueOnce(freshReq.promise)

    const store = usePapers()
    store.selectedId = 'paper-a'
    store.blocks = [block('old', 'paper-a', { content_text: 'old' })]

    const pSilent = store.silentReloadAndMerge()
    const pLoad = store.loadBlocks()

    freshReq.resolve([block('new-1', 'paper-a'), block('new-2', 'paper-a')])
    await pLoad
    expect(store.blocks.map(b => b.id)).toEqual(['new-1', 'new-2'])

    silentReq.resolve([block('stale', 'paper-a')])
    await pSilent

    expect(store.blocks.map(b => b.id)).toEqual(['new-1', 'new-2'])
  })

  it('silentReloadAndMerge 合并 formulas_meta、image_meta、tables_meta、answer_items 与 content_text', async () => {
    const store = usePapers()
    store.selectedId = 'paper-a'
    const existing = block('b1', 'paper-a', {
      content_text: 'old text',
      media_status: 'pending',
      missing_media_count: 1,
      formulas_meta: [],
      image_meta: [],
      tables_meta: [],
      answer_items: [],
    })
    store.blocks = [existing]
    const arrayRef = store.blocks

    vi.mocked(papersApi.blocks).mockResolvedValue([
      block('b1', 'paper-a', {
        content_text: 'new text',
        media_status: 'ready',
        missing_media_count: 0,
        formulas_meta: [{ kind: 'omml', mathml: '<math/>' }],
        image_meta: [{ width_px: 100 }],
        tables_meta: [{ rows: 1, cols: 1, cells: [['x']] }],
        answer_items: [{ num: 1, content_text: 'A' }],
      }),
    ])

    await store.silentReloadAndMerge()

    expect(store.blocks).toBe(arrayRef)
    expect(store.blocks[0].content_text).toBe('new text')
    expect(store.blocks[0].media_status).toBe('ready')
    expect(store.blocks[0].formulas_meta).toEqual([{ kind: 'omml', mathml: '<math/>' }])
    expect(store.blocks[0].image_meta).toEqual([{ width_px: 100 }])
    expect(store.blocks[0].tables_meta).toEqual([{ rows: 1, cols: 1, cells: [['x']] }])
    expect(store.blocks[0].answer_items).toEqual([{ num: 1, content_text: 'A' }])
  })

  it('loadBlocks 与 silentReloadAndMerge 请求失败时不抛出未捕获异常', async () => {
    const store = usePapers()
    store.selectedId = 'paper-a'
    store.blocks = [block('b1', 'paper-a')]
    vi.mocked(papersApi.blocks).mockRejectedValue(new Error('network boom'))

    await expect(store.loadBlocks()).resolves.toBeUndefined()
    await expect(store.silentReloadAndMerge()).resolves.toBeUndefined()
    expect(store.blocks.map(b => b.id)).toEqual(['b1'])
  })

  it('pollPapersList 发现当前 selectedId 已被后端删除时清空 selectedId、blocks、缓存与定时器', async () => {
    vi.useFakeTimers()
    try {
      const store = usePapers()
      store.papers = [
        { id: 'paper-a', filename: 'a.docx', file_type: 'docx', status: 'splitting', progress: 50 } as Paper,
        { id: 'paper-b', filename: 'b.docx', file_type: 'docx', status: 'done', progress: 100 } as Paper,
      ]
      store.selectedId = 'paper-a'
      store.blocks = [block('b1', 'paper-a')]
      store.blocksCache.set('paper-a:question', [block('b1', 'paper-a')])
      store.scheduleSilentRefresh()
      store.subscribeOne('paper-a')

      vi.spyOn(papersApi, 'list').mockResolvedValue([
        { id: 'paper-b', filename: 'b.docx', file_type: 'docx', status: 'done', progress: 100 } as Paper,
      ])

      await store.pollPapersList()

      expect(store.selectedId).toBeNull()
      expect(store.blocks).toEqual([])
      expect(store.blocksCache.has('paper-a:question')).toBe(false)
      expect(store.silentRefreshTimer).toBeNull()
      expect(store.currentSub).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })
})
