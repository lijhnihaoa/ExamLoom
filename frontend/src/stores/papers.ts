import { defineStore } from 'pinia'
import { papersApi, type Paper, type Block } from '../api/papers'

// select/setRegion 命中 cache 时的 silent refresh 延后窗口（毫秒）。
// 立即 refresh 会与 SSE preview_ready 已 patch 的 media_status 抢回写，
// 把 'ready' 倒回 'partial'，UI 看着"媒体生成中"角标闪一下。
// 延后到用户切完卷子停下来看时校验，且 debounce 避免快速来回切卷打到后端。
const SILENT_REFRESH_DELAY_MS = 1500

// 当存在 in-flight paper 时 papers list 轮询间隔。
// 浏览器 HTTP/1.1 对 same-origin 默认 6 并发连接，因此最多保留 1 个
// EventSource (selected paper)，其余 paper 进度通过周期性 list 拉取。
const PAPERS_POLL_INTERVAL_MS = 1500

// 首次加载 papers list 失败后的重试间隔（毫秒）。
// refresh() 是挂载时唯一的列表加载入口，且无 polling 兜底（poll 在 refresh
// 成功后才启动）。开发态后端 --reload 重启窗口里这次请求会偶发 Network Error，
// 若不重试列表会永久空白直到手动刷新页面。与 pollPapersList 的"下次再试"对齐。
const REFRESH_RETRY_DELAY_MS = 1500

// 散题集虚拟卷恒置顶；其余按后端返回顺序（created_at desc）。
function sortPapers(list: Paper[]): Paper[] {
  const scratch = list.filter(p => p.id === 'scratchpad')
  const rest = list.filter(p => p.id !== 'scratchpad')
  return [...scratch, ...rest]
}

// TODO: 间歇 bug 诊断 — 上传高峰期选 done 卷子偶发"题目 0"
// 用 console.warn 才能被 vite 转发到 dev server log (.run/frontend.log)
// 修好后整段连同所有 bg(...) 调用一并删除
function bg(action: string, details?: Record<string, unknown>): void {
  const ts = new Date().toISOString().slice(11, 23)
  console.warn('[bg]', ts, action, details ?? '')
}

export const usePapers = defineStore('papers', {
  state: () => ({
    papers: [] as Paper[],
    selectedId: null as string | null,
    blocks: [] as Block[],
    region: 'question' as 'question' | 'answer',
    search: '',
    blocksRequestSeq: 0,
    blocksCache: new Map<string, Block[]>(),
    silentRefreshTimer: null as ReturnType<typeof setTimeout> | null,
    // 同一时刻最多 1 个 EventSource：currentSub 关联当前订阅的 paper。
    // 浏览器 HTTP/1.1 6 connection limit 下，多 paper SSE 会占满连接池
    // 导致 GET /blocks 排队 hang 住，前端看到"题目 0 / 没有匹配的题块"。
    currentSubPid: null as string | null,
    currentSub: null as EventSource | null,
    papersPollTimer: null as ReturnType<typeof setInterval> | null,
    refreshRetryTimer: null as ReturnType<typeof setTimeout> | null,
  }),
  actions: {
    async refresh() {
      let list: Paper[]
      try {
        list = await papersApi.list()
      } catch {
        // 偶发失败（多见于后端 --reload 重启窗口）：保留现有列表，定时重试。
        // 不重试会让首次加载的空列表永久卡住，表现为"偶有加载不出来试卷"。
        this.scheduleRefreshRetry()
        return
      }
      this.clearRefreshRetry()
      this.papers = sortPapers(list)
      bg('refresh', { n: this.papers.length })
      // 不再为每个 in-flight paper 单独订阅 SSE（旧实现会撑爆 6 connection
      // limit）；改为：选中哪份才订哪份，其余通过 polling 周期性拉 list。
      this.ensurePapersPoll()
    },
    scheduleRefreshRetry() {
      if (this.refreshRetryTimer) return
      this.refreshRetryTimer = setTimeout(() => {
        this.refreshRetryTimer = null
        this.refresh()
      }, REFRESH_RETRY_DELAY_MS)
    },
    clearRefreshRetry() {
      if (this.refreshRetryTimer) {
        clearTimeout(this.refreshRetryTimer)
        this.refreshRetryTimer = null
      }
    },
    async upload(file: File): Promise<{ reused: boolean; id: string }> {
      // 占位行：HTTP 上传期间立即在 PaperList 顶部显示一行"上传中"，
      // 让用户看到选了什么文件、传到哪了。HTTP 完成后用后端返回的真实
      // paper 原地替换；失败则移除占位行并把错误抛给调用方处理。
      const tempId = `__pending__${Date.now()}_${Math.random().toString(36).slice(2)}`
      const placeholder: Paper = {
        id: tempId,
        filename: file.name,
        file_type: 'docx',  // v1 仅 docx，PDF 已在上传入口收口
        status: 'uploading',
        progress: 0,
      }
      this.papers.unshift(placeholder)
      this.papers = sortPapers(this.papers)
      try {
        const p = await papersApi.upload(file, (loaded, total) => {
          const row = this.papers.find(x => x.id === tempId)
          if (row && total) row.progress = Math.round((loaded / total) * 100)
        })
        // 移除 placeholder
        this.papers = this.papers.filter(x => x.id !== tempId)
        if (p.reused) {
          // 复用路径：把后端返回的行去重后置顶。
          // 不调 refresh 避免 await 期间与其他并发上传 race，
          // 把已 filter 的 placeholder 误"复活"成 ghost 行。
          this.papers = [p, ...this.papers.filter(x => x.id !== p.id)]
        } else {
          // 新建路径：插到列表顶部。不再立即 subscribe SSE —— 由 select
          // 触发的 subscribeOne 接管，进度更新由 polling 兜底。
          this.papers.unshift(p)
        }
        this.papers = sortPapers(this.papers)
        this.ensurePapersPoll()
        return { reused: p.reused, id: p.id }
      } catch (e) {
        this.papers = this.papers.filter(x => x.id !== tempId)
        throw e
      }
    },
    subscribeOne(pid: string) {
      // 切换前先卸载旧 EventSource（保证全局只有 1 个长连接）
      if (this.currentSubPid === pid && this.currentSub) return
      this.unsubscribeOne()

      const base = import.meta.env.DEV ? 'http://localhost:4100' : ''
      const es = new EventSource(`${base}/api/papers/${pid}/progress`)
      this.currentSub = es
      this.currentSubPid = pid
      bg('sse:subscribe', { pid })

      const patch = (data: Partial<Paper>) => {
        const p = this.papers.find(x => x.id === pid)
        if (p) Object.assign(p, data)
      }
      es.addEventListener('progress', e => {
        const d = JSON.parse((e as MessageEvent).data)
        patch({ status: d.stage || 'splitting', progress: d.progress, stage_message: d.stage })
      })
      es.addEventListener('structure_ready', e => {
        const d = JSON.parse((e as MessageEvent).data)
        patch({
          status: 'structure_ready',
          progress: d.progress ?? 78,
          stage_message: 'structure_ready',
        })
        if (d.displayable !== false && this.selectedId === pid) {
          bg('sse:structure_ready -> loadBlocks', { pid, displayable: d.displayable })
          this.loadBlocks()
        }
      })
      es.addEventListener('preview_ready', e => {
        const d = JSON.parse((e as MessageEvent).data)
        patch({
          status: d.stage || 'preview_ready',
          progress: d.progress ?? 88,
          stage_message: d.stage || 'preview_ready',
        })
        const ids: string[] | undefined = d.ready_block_ids
        if (this.selectedId !== pid) return
        if (Array.isArray(ids) && ids.length && this.blocks.length) {
          bg('sse:preview_ready (patch media_status)', { pid, idsN: ids.length, blocksN: this.blocks.length })
          const set = new Set(ids)
          for (const b of this.blocks) {
            if (set.has(b.id)) {
              b.media_status = 'ready'
              b.missing_media_count = 0
            }
          }
        } else {
          // SSE replay / structure_ready 没触发 → 降级
          bg('sse:preview_ready -> loadBlocks (fallback)', { pid, idsN: ids?.length, blocksN: this.blocks.length })
          this.loadBlocks()
        }
      })
      es.addEventListener('media_ready', e => {
        const d = JSON.parse((e as MessageEvent).data)
        patch({
          status: d.stage || 'media_ready',
          progress: d.progress ?? 98,
          stage_message: d.stage || 'media_ready',
        })
        if (this.selectedId === pid) {
          bg('sse:media_ready -> silentReload', { pid })
          this.silentReloadAndMerge()
        }
      })
      es.addEventListener('done', () => {
        patch({ status: 'done', progress: 100 })
        bg('sse:done -> auto unsubscribe + silentReload', { pid })
        this.unsubscribeOne()
        if (this.selectedId === pid) this.silentReloadAndMerge()
      })
      es.addEventListener('failed', e => {
        const d = JSON.parse((e as MessageEvent).data)
        patch({ status: 'failed', error_message: d.error })
        bg('sse:failed -> auto unsubscribe', { pid })
        this.unsubscribeOne()
      })
    },
    unsubscribeOne() {
      if (this.currentSub) {
        bg('sse:unsubscribe', { pid: this.currentSubPid })
        this.currentSub.close()
      }
      this.currentSub = null
      this.currentSubPid = null
    },
    ensurePapersPoll() {
      // 只在还有 in-flight paper 时跑轮询；全部 done/failed 后自动停。
      const anyInFlight = this.papers.some(p =>
        p.status !== 'done' && p.status !== 'failed' && !p.id.startsWith('__pending__'))
      if (!anyInFlight) {
        this.stopPapersPoll()
        return
      }
      if (this.papersPollTimer) return
      bg('poll:start', { interval: PAPERS_POLL_INTERVAL_MS })
      this.papersPollTimer = setInterval(() => this.pollPapersList(), PAPERS_POLL_INTERVAL_MS)
    },
    stopPapersPoll() {
      if (this.papersPollTimer) {
        bg('poll:stop')
        clearInterval(this.papersPollTimer)
        this.papersPollTimer = null
      }
    },
    async pollPapersList() {
      let fresh: Paper[]
      try {
        fresh = await papersApi.list()
      } catch {
        return  // 忽略偶发失败，下次再试
      }
      const byId = new Map(fresh.map(p => [p.id, p]))
      // 1. 更新已有 paper 的 status/progress（跳过 currentSub 对应那份 —
      // SSE 实时数据比 list 写库滞后更新）
      for (const local of this.papers) {
        if (local.id.startsWith('__pending__')) continue
        if (this.currentSubPid === local.id) continue
        const fp = byId.get(local.id)
        if (fp) Object.assign(local, fp)
      }
      // 2. 删除其它 tab/进程删掉的 paper
      const freshIds = new Set(fresh.map(p => p.id))
      this.papers = sortPapers(
        this.papers.filter(p => freshIds.has(p.id) || p.id.startsWith('__pending__'))
      )
      // 3. 处理 selected paper 被其它途径完成 / 失败的情况：转为 done/failed
      // 后该 paper 不再 in-flight，下一轮 ensurePapersPoll 会自动停 timer。
      this.ensurePapersPoll()
    },
    scheduleSilentRefresh() {
      if (this.silentRefreshTimer) clearTimeout(this.silentRefreshTimer)
      this.silentRefreshTimer = setTimeout(() => {
        this.silentRefreshTimer = null
        this.silentReloadAndMerge()
      }, SILENT_REFRESH_DELAY_MS)
    },
    async select(id: string) {
      if (id.startsWith('__pending__')) return
      const prevId = this.selectedId
      this.selectedId = id
      const key = `${id}:${this.region}`
      const cached = this.blocksCache.get(key)
      bg('select', { id, prevId, region: this.region, cacheHit: !!cached, cachedN: cached?.length, curBlocksN: this.blocks.length })

      // SSE 切换：只订阅当前 selected paper（如果还在解析中）
      const paper = this.papers.find(p => p.id === id)
      const needSse = !!paper && paper.status !== 'done' && paper.status !== 'failed'
      if (needSse) {
        this.subscribeOne(id)
      } else {
        this.unsubscribeOne()
      }

      if (cached) {
        this.blocks = cached  // 瞬时显示，无闪空
        bg('blocks-set:select-cache-hit', { n: cached.length, key })
        this.scheduleSilentRefresh()
      } else {
        this.blocks = []
        bg('blocks-set:select-cache-miss-reset', { key })
        await this.loadBlocks()
      }
    },
    setRegion(r: 'question' | 'answer') {
      const prev = this.region
      this.region = r
      const key = `${this.selectedId}:${r}`
      const cached = this.blocksCache.get(key)
      bg('setRegion', { from: prev, to: r, paper: this.selectedId, cacheHit: !!cached, cachedN: cached?.length })
      if (cached) {
        this.blocks = cached
        bg('blocks-set:setRegion-cache-hit', { n: cached.length, key })
        this.scheduleSilentRefresh()
      } else {
        this.blocks = []
        bg('blocks-set:setRegion-cache-miss-reset', { key })
        this.loadBlocks()
      }
    },
    async loadBlocks() {
      const requestId = ++this.blocksRequestSeq
      const selectedId = this.selectedId
      const region = this.region
      bg('loadBlocks:start', { seq: requestId, paper: selectedId, region })
      if (!selectedId) {
        this.blocks = []
        bg('blocks-set:loadBlocks-no-selected', {})
        return
      }
      const blocks = await papersApi.blocks(selectedId, region)
      const stale = requestId !== this.blocksRequestSeq
      const contextChanged = this.selectedId !== selectedId || this.region !== region
      bg('loadBlocks:resp', {
        seq: requestId, curSeq: this.blocksRequestSeq, paper: selectedId, region,
        n: blocks.length, stale, contextChanged,
      })
      if (stale) return
      if (contextChanged) return
      this.blocks = blocks
      bg('blocks-set:loadBlocks-write', { n: blocks.length, paper: selectedId, region })
      this.blocksCache.set(`${selectedId}:${region}`, blocks)
    },
    async silentReloadAndMerge() {
      if (this.silentRefreshTimer) {
        clearTimeout(this.silentRefreshTimer)
        this.silentRefreshTimer = null
      }
      const selectedId = this.selectedId
      const region = this.region
      const prevN = this.blocks.length
      bg('silent:start', { paper: selectedId, region, prevN })
      if (!selectedId) return
      const fresh = await papersApi.blocks(selectedId, region)
      const contextChanged = this.selectedId !== selectedId || this.region !== region
      bg('silent:resp', {
        paper: selectedId, region, freshN: fresh.length,
        prevN: this.blocks.length, contextChanged,
      })
      if (contextChanged) return
      const byId = new Map(fresh.map(b => [b.id, b]))
      for (const b of this.blocks) {
        const f = byId.get(b.id)
        if (f) {
          b.media_status = f.media_status
          b.missing_media_count = f.missing_media_count
          b.media_error = f.media_error
        }
      }
      // 防御：如果 fresh 比当前多/少（理论不发生），整体替换
      if (this.blocks.length !== fresh.length) {
        this.blocks = fresh
        bg('blocks-set:silent-replace', { n: fresh.length, prevN, paper: selectedId, region })
      }
      this.blocksCache.set(`${selectedId}:${region}`, this.blocks)
    },
    async remove(id: string) {
      await papersApi.remove(id)
      this.papers = this.papers.filter(p => p.id !== id)
      for (const key of [...this.blocksCache.keys()]) {
        if (key.startsWith(`${id}:`)) this.blocksCache.delete(key)
      }
      if (this.selectedId === id) {
        this.selectedId = null
        this.blocks = []
        if (this.silentRefreshTimer) {
          clearTimeout(this.silentRefreshTimer)
          this.silentRefreshTimer = null
        }
      }
      if (this.currentSubPid === id) this.unsubscribeOne()
      this.ensurePapersPoll()
    },
    // 归档:从试卷栏(活跃列表)收起,块仍在→成品可重复导出。乐观移出本地列表。
    async archive(id: string) {
      await papersApi.setArchived(id, true)
      this.papers = this.papers.filter(p => p.id !== id)
      if (this.selectedId === id) {
        this.selectedId = null
        this.blocks = []
      }
      if (this.currentSubPid === id) this.unsubscribeOne()
    },
    // 恢复:从已归档调回活跃列表。后端返回该 paper,插回并按规则排序。
    async unarchive(id: string): Promise<Paper> {
      const p = await papersApi.setArchived(id, false)
      this.papers = sortPapers([p, ...this.papers.filter(x => x.id !== p.id)])
      return p
    },
    // 删除护栏:查该卷题块被多少成品引用(删除会级联毁掉这些成品里的题)。
    async usage(id: string): Promise<number> {
      const r = await papersApi.usage(id)
      return r.project_count
    },
  },
})
