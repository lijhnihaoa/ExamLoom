<script setup lang="ts">
import { computed, ref, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { VueDraggableNext } from 'vue-draggable-next'
import { usePapers } from '../stores/papers'
import { useProjects } from '../stores/projects'
import { papersApi, type Block } from '../api/papers'
import { onEsc, offEsc } from '../utils/escBus'
import FormulaImg from './FormulaImg.vue'
import PasteQuestionDialog from './PasteQuestionDialog.vue'
import InlineError from './InlineError.vue'
import { stripLeadingNumber, stripLineLeadingWs } from '../utils/stripNumber'

type Part =
  | { kind: 'text'; value: string }
  | { kind: 'formula'; idx: number }
  | { kind: 'table'; idx: number }

function splitContent(text: string): Part[] {
  const re = /⟦([FT])(\d+)⟧/g
  const out: Part[] = []
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    if (m.index > last) out.push({ kind: 'text', value: text.slice(last, m.index) })
    const idx = parseInt(m[2], 10)
    out.push(m[1] === 'F'
      ? { kind: 'formula', idx }
      : { kind: 'table', idx })
    last = m.index + m[0].length
  }
  if (last < text.length) out.push({ kind: 'text', value: text.slice(last) })
  return out
}

const store = usePapers()
const projects = useProjects()

const isScratchpad = computed(() => store.selectedId === 'scratchpad')
const pasteOpen = ref(false)

// Task 18: 每个 block_id 在当前画布中被引用的次数（仅 question slot）
const canvasCountByBlock = computed<Record<string, number>>(() => {
  const m: Record<string, number> = {}
  for (const row of projects.canvasRows) {
    if (row.slot !== 'question') continue
    m[row.block_id] = (m[row.block_id] ?? 0) + 1
  }
  return m
})
function canvasCount(id: string): number {
  return canvasCountByBlock.value[id] ?? 0
}

// pulse：当某 block 的 canvas 次数增加时触发 1s 角标动画
const pulseIds = ref<Set<string>>(new Set())
watch(canvasCountByBlock, (next, prev) => {
  if (!prev) return
  let touched = false
  for (const id of Object.keys(next)) {
    if ((next[id] ?? 0) > (prev[id] ?? 0)) {
      pulseIds.value.add(id)
      touched = true
      setTimeout(() => {
        pulseIds.value.delete(id)
        pulseIds.value = new Set(pulseIds.value)
      }, 1000)
    }
  }
  if (touched) pulseIds.value = new Set(pulseIds.value)
}, { deep: true })

function openPaste() { pasteOpen.value = true }
function onPasteClose() { pasteOpen.value = false }
async function onPasteDone() {
  pasteOpen.value = false
  await store.loadBlocks()
}

// 已实施 structure_ready 之后 blocks 才"可显示"。在此之前选中卷子，
// 旧实现会显示"没有匹配的题块"，对用户像是解析失败 —— 改成骨架屏。
const STRUCTURE_READY_STATES = new Set([
  'structure_ready', 'preview_ready', 'partial_ready', 'media_ready', 'done',
  // 散题集虚拟卷不走解析管道，初始就是 'ready'
  'ready',
])
const STAGE_HINT: Record<string, string> = {
  uploading:       '上传中…',
  queued:          '排队等待解析…',
  extracting:      '抽取文档结构…',
  splitting:       '识别题块边界…',
  scoring:         '评估题目类型…',
  formula_preview: '生成公式预览…',
  store:           '保存到数据库…',
}
const selectedPaper = computed(() =>
  store.selectedId ? store.papers.find(p => p.id === store.selectedId) : null
)
const parseFailed = computed(() => selectedPaper.value?.status === 'failed')
const structureReady = computed(() => {
  const s = selectedPaper.value?.status
  return s ? STRUCTURE_READY_STATES.has(s) : false
})

function fileTypeIcon(t?: string): string {
  if (t === 'docx') return '📘'
  if (t === 'pdf_text' || t === 'pdf_scan') return '📕'
  return '📄'
}

function blockNumLabel(b: Block): string | number {
  if (b.original_number != null) return b.original_number
  const nums = (b.answer_items ?? []).map(i => i.num).filter(n => n != null)
  if (nums.length === 0) return '—'
  const mn = Math.min(...nums), mx = Math.max(...nums)
  return mn === mx ? mn : `${mn}-${mx}`
}

const filtered = computed(() => {
  const q = store.search.toLowerCase().trim()
  return store.blocks.filter(b =>
    !q ||
    (b.content_text || '').toLowerCase().includes(q) ||
    String(b.original_number || '').includes(q)
  )
})

// section_header 是分组标题不是题，按钮上的数字应排除
const realCount = computed(() =>
  store.blocks.filter(b => b.type !== 'section_header').length
)

function addToCanvas(blockId: string) {
  const b = filtered.value.find(x => x.id === blockId)
  if (!b || b.type === 'section_header') return
  if (!projects.currentId) {
    errorMsg.value = '请先在顶栏选择或新建一个组卷'
    return
  }
  const withAnswer = !!projects.current?.drag_with_answer
  projects.addBlock(blockId, withAnswer)
}

async function deleteFailedPaper() {
  const p = selectedPaper.value
  if (!p) return
  if (!confirm(`确认删除解析失败的试卷「${p.filename}」？`)) return
  try {
    await store.remove(p.id)
    if (projects.currentId) {
      try {
        await projects.reloadCurrentBlocks()
      } catch {
        // 刷新画布失败不阻塞删除结果
      }
    }
  } catch (e: any) {
    errorMsg.value = `删除失败：${e?.message || e}`
  }
}

const errorMsg = ref<string | null>(null)

// ===== 多选「批量加入当前项目」=====
const selectMode = ref(false)
const selectedIds = ref<Set<string>>(new Set())

// 分节标题不可选;选择全集只含真题块
const selectableBlocks = computed(() =>
  filtered.value.filter(b => b.type !== 'section_header')
)
const allSelected = computed(() =>
  selectableBlocks.value.length > 0 &&
  selectableBlocks.value.every(b => selectedIds.value.has(b.id))
)

function toggleSelectMode() {
  selectMode.value = !selectMode.value
  if (!selectMode.value) selectedIds.value = new Set()
}
function toggleSelect(b: Block) {
  if (b.type === 'section_header') return
  const next = new Set(selectedIds.value)
  next.has(b.id) ? next.delete(b.id) : next.add(b.id)
  selectedIds.value = next
}
function toggleSelectAll() {
  selectedIds.value = allSelected.value
    ? new Set()
    : new Set(selectableBlocks.value.map(b => b.id))
}
async function addSelected() {
  if (!selectedIds.value.size || !projects.current) return
  // 按网格顺序加入,而非点击顺序
  const ids = selectableBlocks.value
    .filter(b => selectedIds.value.has(b.id))
    .map(b => b.id)
  const withAnswer = !!projects.current.drag_with_answer
  try {
    await projects.addBlocks(ids, withAnswer)
    selectMode.value = false
    selectedIds.value = new Set()
  } catch (e: any) {
    errorMsg.value = `批量加入失败：${e?.message || e}`
  }
}

// 切换试卷 / 题答 region 时,选择失效,退出选择模式
watch([() => store.selectedId, () => store.region], () => {
  selectMode.value = false
  selectedIds.value = new Set()
})

onMounted(() => onEsc('block-grid-select', () => {
  if (!selectMode.value) return false
  selectMode.value = false
  selectedIds.value = new Set()
  return true
}))
onUnmounted(() => offEsc('block-grid-select'))

async function deleteScratchBlock(blockId: string) {
  if (!confirm('删除这道散题？引用了它的组卷画布内容会一并消失。')) return
  try {
    await papersApi.removeBlock(blockId)
    await store.loadBlocks()
  } catch (e: any) {
    errorMsg.value = `删除失败：${e?.message || e}`
    return
  }
  if (projects.currentId) {
    try {
      await projects.reloadCurrentBlocks()
    } catch {
      // 忽略画布刷新偶发失败，避免误报散题删除失败
    }
  }
}

const imageUrl = (id: string) => papersApi.imageUrl(id)

function cellSpan(b: Block, tableIdx: number, rowIdx: number, cellIdx: number): number {
  return b.tables_meta?.[tableIdx - 1]?.cell_spans?.[rowIdx]?.[cellIdx] ?? 1
}

function cellRowSpan(b: Block, tableIdx: number, rowIdx: number, cellIdx: number): number {
  return b.tables_meta?.[tableIdx - 1]?.cell_rowspans?.[rowIdx]?.[cellIdx] ?? 1
}

function imageStyle(b: Block, idx: number) {
  const pct = b.image_meta?.[idx]?.display_width_pct
  return pct ? { maxWidth: `${pct}%` } : undefined
}

function onMove(evt: { draggedContext: { element: Block } }) {
  return evt.draggedContext.element.type !== 'section_header'
}

// 题目 / 答案 tab 各自独立的 scrollTop。切 tab 时记录旧 region 位置，
// 等新 region 的 blocks 渲染完成后再恢复。
const scrollEl = ref<HTMLElement | null>(null)
const scrollPos: Record<'question' | 'answer', number> = { question: 0, answer: 0 }
const pendingRestore = ref<'question' | 'answer' | null>(null)

function switchRegion(r: 'question' | 'answer') {
  if (r === store.region) return
  if (scrollEl.value) scrollPos[store.region] = scrollEl.value.scrollTop
  pendingRestore.value = r
  store.setRegion(r)
}

// blocks 替换（cache hit 同步 / cache miss 异步）后恢复目标 region 的 scrollTop
watch(() => store.blocks, async () => {
  const target = pendingRestore.value
  if (!target || target !== store.region) return
  await nextTick()
  if (scrollEl.value) scrollEl.value.scrollTop = scrollPos[target]
  pendingRestore.value = null
})

// 换试卷时两个 region 的位置都失效，重置
watch(() => store.selectedId, () => {
  scrollPos.question = 0
  scrollPos.answer = 0
  pendingRestore.value = null
})

// 拖到组卷区时,产出最小可渲染的 ProjectBlockRow 占位对象;
// CanvasArea @add 会把它换成后端返回的真实行。
function cloneToPending(b: Block) {
  if (b.type === 'section_header') {
    // section header 是只读分节条，不允许拖入 canvas（兜底，:move 已先拦截）
    return false
  }
  // 与后端 _canvas_content_text 行为对齐：
  // 先剥首行题号（与 header 重复），再剥每行行首空白
  const content = stripLineLeadingWs(
    stripLeadingNumber(b.content_text, b.original_number)
  )
  return {
    id: '__pending__' + b.id + '_' + Date.now(),
    project_id: '',
    block_id: b.id,
    slot: b.region,
    sort_order: 0,
    block: {
      id: b.id,
      paper_id: b.paper_id,
      region: b.region,
      type: b.type,
      original_number: b.original_number,
      paired_block_id: null,
      content_text: content,
      image_path: b.image_path ?? null,
      image_meta: b.image_meta,
      formulas_meta: b.formulas_meta,
      tables_meta: b.tables_meta,
    },
  }
}
</script>

<template>
  <!-- 未选试卷 -->
  <div v-if="!store.selectedId" class="bg-empty-wrap">
    <div class="bg-empty">
      <div class="bg-empty-icon">📋</div>
      <div class="bg-empty-msg">选择一份试卷查看题块</div>
    </div>
  </div>

  <!-- 解析失败 -->
  <div v-else-if="parseFailed" class="bg-wrap">
    <div class="bg-head">
      <div class="bg-title">
        <div class="bg-name" :title="selectedPaper?.filename || ''">
          {{ fileTypeIcon(selectedPaper?.file_type) }} {{ selectedPaper?.filename }}
        </div>
        <div class="bg-sub">{{ selectedPaper?.file_type || '—' }}</div>
      </div>
    </div>
    <div class="bg-empty">
      <div class="bg-empty-icon">⚠</div>
      <div class="bg-empty-msg err">解析失败</div>
      <div class="bg-empty-sub">{{ selectedPaper?.error_message || '未知错误' }}</div>
      <button class="bg-fail-del" @click="deleteFailedPaper">删除此试卷</button>
    </div>
  </div>

  <!-- 解析中骨架屏（structure_ready 之前） -->
  <div v-else-if="!structureReady" class="bg-wrap" aria-label="正在解析中">
    <div class="bg-head">
      <div class="bg-title">
        <div class="bg-name" :title="selectedPaper?.filename || ''">
          {{ fileTypeIcon(selectedPaper?.file_type) }} {{ selectedPaper?.filename }}
        </div>
        <div class="bg-sub">
          {{ STAGE_HINT[selectedPaper?.status || ''] || '正在解析…' }}
          <span v-if="selectedPaper?.progress != null">{{ selectedPaper.progress }}%</span>
        </div>
      </div>
    </div>
    <div class="bg-body">
      <div class="skeleton-grid">
        <div v-for="i in 8" :key="i" class="skel-card">
          <div class="skel-line w-30"></div>
          <div class="skel-line w-90"></div>
          <div class="skel-line w-70"></div>
          <div class="skel-line w-50"></div>
        </div>
      </div>
    </div>
  </div>

  <!-- 正常态 / 散题集 -->
  <div v-else class="bg-wrap">
    <InlineError v-if="errorMsg" :message="errorMsg" @dismiss="errorMsg = null" />
    <div class="bg-head">
      <div class="bg-title">
        <div class="bg-name" :title="selectedPaper?.filename || ''">
          {{ fileTypeIcon(selectedPaper?.file_type) }} {{ selectedPaper?.filename }}
        </div>
        <div class="bg-sub">{{ selectedPaper?.file_type || '—' }} · {{ realCount }} 题</div>
      </div>

      <!-- region 分段控件（非散题集） -->
      <div v-if="!isScratchpad" class="region-seg">
        <button
          class="seg-btn"
          :class="{ active: store.region === 'question' }"
          @click="switchRegion('question')"
        >题目<span v-if="store.region === 'question'" class="seg-count"> {{ realCount }}</span></button>
        <button
          class="seg-btn"
          :class="{ active: store.region === 'answer' }"
          @click="switchRegion('answer')"
        >答案<span v-if="store.region === 'answer'" class="seg-count"> {{ realCount }}</span></button>
      </div>

      <!-- 散题集粘贴按钮 -->
      <button v-if="isScratchpad" class="paste-btn" @click="openPaste">＋ 粘贴新题</button>

      <!-- 多选开关 -->
      <button
        class="select-toggle"
        :class="{ active: selectMode }"
        :title="selectMode ? '退出多选' : '多选题块批量加入组卷'"
        @click="toggleSelectMode"
      >{{ selectMode ? '完成' : '☑ 选择' }}</button>

      <!-- 搜索框 -->
      <div class="search-wrap">
        <input v-model="store.search" class="search-input" placeholder="搜索题块…">
      </div>
    </div>

    <!-- 多选操作条 -->
    <div v-if="selectMode" class="select-bar">
      <button class="sel-link" @click="toggleSelectAll">
        {{ allSelected ? '取消全选' : '全选' }}
      </button>
      <span class="sel-count">已选 {{ selectedIds.size }} 道</span>
      <div class="sel-spacer"></div>
      <span v-if="!projects.current" class="sel-hint">先在顶栏选/建一个组卷</span>
      <button
        class="sel-add"
        :disabled="!selectedIds.size || !projects.current"
        @click="addSelected"
      >加入{{ projects.current ? `《${projects.current.name}》` : '组卷' }}</button>
    </div>

    <div class="bg-body scroll" ref="scrollEl">
      <VueDraggableNext
        :list="filtered"
        :group="{ name: 'blocks', pull: 'clone', put: false }"
        :sort="false"
        :clone="cloneToPending"
        :move="onMove"
        :disabled="selectMode"
        class="bg-grid"
        item-key="id"
      >
        <div
          v-for="b in filtered"
          :key="b.id"
          class="q-card"
          :class="[b.type, {
            scratch: isScratchpad,
            selecting: selectMode && b.type !== 'section_header',
            selected: selectedIds.has(b.id),
          }]"
          :title="b.type === 'section_header'
            ? '分节标题（不可拖）'
            : (selectMode ? '点击选择 / 取消' : '拖到右侧 / 或双击添加')"
          @click="selectMode && toggleSelect(b)"
          @dblclick="!selectMode && addToCanvas(b.id)"
        >
          <!-- 多选勾选角标 -->
          <div
            v-if="selectMode && b.type !== 'section_header'"
            class="qc-check"
            :class="{ on: selectedIds.has(b.id) }"
          >{{ selectedIds.has(b.id) ? '✓' : '' }}</div>
          <!-- section_header: 横条样式，不可拖入画布 -->
          <div v-if="b.type === 'section_header'" class="section-text">
            {{ stripLineLeadingWs(b.content_text) }}
          </div>

          <!-- 普通题块 -->
          <template v-else>
            <!-- 散题集：hover 出删除按钮 -->
            <button
              v-if="isScratchpad && !selectMode"
              class="qc-del"
              title="删除这道散题"
              @click.stop="deleteScratchBlock(b.id)"
            >×</button>
            <!-- ×N 角标：标记此题块在画布中被引用的次数；增加时 pulse 1s -->
            <div
              v-else-if="!selectMode && canvasCount(b.id) > 0"
              class="qc-badge"
              :class="{ pulse: pulseIds.has(b.id) }"
            >×{{ canvasCount(b.id) }}</div>

            <!-- 卡片头：题号 chip + media badge -->
            <div class="qc-top">
              <span class="qc-num">{{ isScratchpad ? '—' : blockNumLabel(b) }}</span>
              <span
                v-if="b.media_status && b.media_status !== 'ready'"
                class="media-badge"
                :class="{ 'media-badge-failed': b.media_status === 'failed' }"
                :title="b.media_error || ''"
              >{{ b.media_status === 'failed' ? '媒体失败' : '媒体生成中' }}{{ b.missing_media_count ? ' ' + b.missing_media_count : '' }}</span>
            </div>

            <!-- 图像块 -->
            <img v-if="b.type === 'image'" :src="imageUrl(b.id)" class="img-body" alt="图像">

            <!-- 结构化块：splitContent + FormulaImg + inline table -->
            <template v-else>
              <pre class="qc-text"><template
                v-for="(part, i) in splitContent(stripLineLeadingWs(b.content_text))"
                :key="i"
              ><FormulaImg
                v-if="part.kind === 'formula'"
                :block-id="b.id"
                :idx="part.idx"
                :mathml="b.formulas_meta?.[part.idx - 1]?.mathml"
                :kind="b.formulas_meta?.[part.idx - 1]?.kind"
                :height-em="b.formulas_meta?.[part.idx - 1]?.height_em"
                :media-status="b.media_status"
              /><table
                v-else-if="part.kind === 'table'"
                class="inline-tbl"
              ><tr
                v-for="(row, ri) in b.tables_meta?.[part.idx - 1]?.cells || []"
                :key="ri"
              ><template
                v-for="(cell, ci) in row"
                :key="ci"
              ><td
                v-if="cellRowSpan(b, part.idx, ri, ci) !== 0"
                :colspan="cellSpan(b, part.idx, ri, ci)"
                :rowspan="cellRowSpan(b, part.idx, ri, ci) > 1 ? cellRowSpan(b, part.idx, ri, ci) : undefined"
              ><template
                v-for="(cellPart, cpi) in splitContent(cell)"
                :key="cpi"
              ><FormulaImg
                v-if="cellPart.kind === 'formula'"
                :block-id="b.id"
                :idx="cellPart.idx"
                :mathml="b.formulas_meta?.[cellPart.idx - 1]?.mathml"
                :kind="b.formulas_meta?.[cellPart.idx - 1]?.kind"
                :height-em="b.formulas_meta?.[cellPart.idx - 1]?.height_em"
                :media-status="b.media_status"
              /><template v-else-if="cellPart.kind === 'text'">{{ cellPart.value }}</template><template v-else>{{ cell }}</template></template></td></template></tr></table><template v-else>{{ part.value }}</template></template></pre>
              <div v-if="b.image_path" class="inline-imgs">
                <img
                  v-for="(_, i) in b.image_path.split(';').filter(Boolean)"
                  :key="i"
                  :src="papersApi.imageUrlAt(b.id, i + 1)"
                  class="inline-img"
                  :style="imageStyle(b, i)"
                  alt="题目插图"
                />
              </div>
            </template>
          </template>
        </div>
      </VueDraggableNext>

      <!-- 散题集底部粘贴占位 -->
      <div
        v-if="isScratchpad"
        class="paste-placeholder"
        title="点击粘贴一道新题加入散题集"
        @click="openPaste"
      >＋ 粘贴新题</div>

      <!-- 非散题集无结果提示 -->
      <div v-if="!filtered.length && !isScratchpad" class="empty-inline">没有匹配的题块</div>
    </div>
  </div>

  <PasteQuestionDialog
    v-if="pasteOpen"
    @close="onPasteClose"
    @done="onPasteDone"
  />
</template>

<style scoped>
/* ===== 整体布局 ===== */
.bg-wrap {
  display: flex;
  flex-direction: column;
  height: 100%;
}

/* ===== 顶部工具条 ===== */
.bg-head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--color-gray-100);
}
.bg-title {
  flex: 1;
  min-width: 0;
}
.bg-name {
  font-size: var(--text-lg);
  font-weight: 600;
  color: var(--color-gray-900);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.bg-sub {
  font-size: var(--text-sm);
  color: var(--color-gray-500);
  margin-top: 2px;
}

/* ===== Region 分段控件 ===== */
.region-seg {
  display: flex;
  background: var(--color-gray-100);
  border-radius: var(--radius-md);
  padding: 2px;
  gap: 2px;
  flex-shrink: 0;
}
.seg-btn {
  border: none;
  background: transparent;
  padding: 3px 10px;
  border-radius: 3px;
  font-size: var(--text-base);
  color: var(--color-gray-600);
  cursor: pointer;
  transition: background var(--transition-base), color var(--transition-base), box-shadow var(--transition-base);
}
.seg-btn.active {
  background: var(--color-white);
  color: var(--color-gray-900);
  box-shadow: var(--shadow-sm);
}
.seg-count {
  font-size: var(--text-xs);
  color: var(--color-gray-500);
}

/* ===== 散题集粘贴按钮 ===== */
.paste-btn {
  flex-shrink: 0;
  padding: 5px 12px;
  border-radius: var(--radius-md);
  font-size: var(--text-base);
  font-weight: 500;
  background: var(--color-amber-bg);
  color: var(--color-amber-fg);
  border: 1px solid var(--color-amber-border);
}
.paste-btn:hover {
  background: var(--color-amber-border);
}

/* ===== 搜索框 ===== */
.search-wrap { flex-shrink: 0; }
.search-input {
  width: 180px;
  padding: 5px 8px;
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-base);
  font-size: var(--text-base);
  font-family: inherit;
  outline: none;
  color: var(--color-gray-900);
}
.search-input:focus {
  border-color: var(--color-primary-400);
}

/* ===== 多选开关 + 操作条 ===== */
.select-toggle {
  flex-shrink: 0;
  padding: 5px 12px;
  border-radius: var(--radius-md);
  font-size: var(--text-base);
  font-weight: 500;
  background: var(--color-white);
  color: var(--color-gray-600);
  border: 1px solid var(--color-gray-200);
  cursor: pointer;
  transition: background var(--transition-base), color var(--transition-base), border-color var(--transition-base);
}
.select-toggle:hover {
  border-color: var(--color-primary-300);
  color: var(--color-primary-700);
}
.select-toggle.active {
  background: var(--color-primary-500);
  color: var(--color-white);
  border-color: var(--color-primary-500);
}
.select-bar {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background: var(--color-primary-50);
  border-bottom: 1px solid var(--color-primary-200);
}
.sel-link {
  border: none;
  background: transparent;
  color: var(--color-primary-700);
  font-size: var(--text-base);
  cursor: pointer;
  padding: 2px 4px;
}
.sel-link:hover { text-decoration: underline; }
.sel-count {
  font-size: var(--text-base);
  color: var(--color-gray-700);
  font-variant-numeric: tabular-nums;
}
.sel-spacer { flex: 1; }
.sel-hint {
  font-size: var(--text-sm);
  color: var(--color-gray-500);
}
.sel-add {
  padding: 5px 14px;
  border-radius: var(--radius-md);
  font-size: var(--text-base);
  font-weight: 600;
  background: var(--color-primary-500);
  color: var(--color-white);
  border: none;
  cursor: pointer;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sel-add:hover:not(:disabled) { background: var(--color-primary-600); }
.sel-add:disabled {
  background: var(--color-gray-200);
  color: var(--color-gray-400);
  cursor: not-allowed;
}

/* ===== 多选态卡片 ===== */
.q-card.selecting {
  cursor: pointer;
  user-select: none;
}
.q-card.selecting:hover {
  border-color: var(--color-primary-300);
}
.q-card.selected {
  border-color: var(--color-primary-500);
  box-shadow: 0 0 0 2px var(--color-primary-200);
  background: var(--color-primary-50);
}
.qc-check {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 1.5px solid var(--color-gray-300);
  background: var(--color-white);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: var(--text-xs);
  font-weight: 700;
  color: var(--color-white);
  z-index: 1;
}
.qc-check.on {
  background: var(--color-primary-500);
  border-color: var(--color-primary-500);
}

/* ===== 网格区域 ===== */
.bg-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 12px;
  background: var(--color-gray-25);
}
.bg-grid {
  display: grid;
  /* 最多 2 列：minmax 下限取「半宽」与「330px 地板」的较大者。
     容器宽时半宽占优 → 放不下第 3 列(gap 10px,半宽减 gap 一半 5px);
     容器窄到 < 330px 时地板占优 → 降为 1 列。
     卡片更宽 → 长题换行更少 → 整行不会被某道长题撑得过长。 */
  grid-template-columns: repeat(auto-fill, minmax(max(330px, calc(50% - 5px)), 1fr));
  gap: 10px;
}

/* ===== 题块卡片 ===== */
.q-card {
  background: var(--color-white);
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-lg);
  padding: 10px 12px;
  cursor: grab;
  position: relative;
  transition: border-color var(--transition-base), box-shadow var(--transition-base), transform var(--transition-base);
}
.q-card:hover {
  border-color: var(--color-primary-200);
  box-shadow: var(--shadow-md);
  transform: translateY(-1px);
}

/* section_header: 横跨整行，不可拖 */
.q-card.section_header {
  grid-column: 1 / -1;
  background: var(--color-gray-50);
  border-left: 3px solid var(--color-primary-400);
  cursor: default;
  padding: 10px 14px;
}
.q-card.section_header:hover {
  transform: none;
  border-color: var(--color-gray-200);
  border-left-color: var(--color-primary-400);
  box-shadow: none;
}
.section-text {
  font-size: var(--text-lg);
  font-weight: 600;
  color: var(--color-gray-700);
  white-space: pre-wrap;
  word-break: break-word;
}

/* ===== 卡片头部行 ===== */
.qc-top {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
  flex-wrap: wrap;
}
.qc-num {
  background: var(--color-primary-50);
  color: var(--color-primary-700);
  font-weight: 600;
  font-size: var(--text-sm);
  padding: 2px 7px;
  border-radius: var(--radius-sm);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
/* ===== media_status 角标 ===== */
.media-badge {
  padding: 1px 5px;
  border-radius: var(--radius-sm);
  background: var(--color-amber-bg);
  color: var(--color-amber-fg);
  font-size: var(--text-xs);
  border: 1px solid var(--color-amber-border);
}
.media-badge-failed {
  background: var(--color-red-bg);
  color: var(--color-red-fg);
  border-color: var(--color-red-border);
}

/* ===== ×N 已加入画布次数角标 ===== */
.qc-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  background: var(--color-primary-500);
  color: var(--color-white);
  min-width: 20px; height: 20px;
  padding: 0 5px; box-sizing: border-box;
  border-radius: 10px;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: var(--text-xs); font-weight: 600;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 1px 3px rgba(99,102,241,0.3);
  pointer-events: none;
}
.qc-badge.pulse { animation: badgePulse 1s ease-out; }

/* ===== 散题集删除按钮（hover 才显） ===== */
.qc-del {
  position: absolute;
  top: 6px;
  right: 6px;
  width: 22px;
  height: 22px;
  border-radius: var(--radius-base);
  display: none;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--color-gray-400);
  cursor: pointer;
  font-size: var(--text-base);
  line-height: 1;
  padding: 0;
}
.q-card.scratch:hover .qc-del,
.q-card.scratch:focus-within .qc-del {
  display: flex;
}
.qc-del:hover {
  background: var(--color-red-bg);
  color: var(--color-red-fg);
}

/* ===== 题文 ===== */
.qc-text {
  font-size: var(--text-md);
  color: var(--color-gray-700);
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
  margin: 0;
  font-family: inherit;
}

/* ===== 图像块 ===== */
.img-body {
  max-width: 100%;
  object-fit: contain;
  display: block;
}

/* ===== 题目插图 ===== */
.inline-imgs { margin-top: 8px; }
/* max-width 与 backend/paper_splitter/services/image_sizing.py
   BLOCK_IMG_MAX_WIDTH_PCT 同步 */
.inline-img {
  max-width: 40%;
  height: auto;
  display: block;
  margin: 4px 0;
}

/* ===== 嵌入表格 ===== */
.inline-tbl {
  border-collapse: collapse;
  margin: 6px 0;
  font-size: 0.95em;
}
.inline-tbl td {
  border: 1px solid var(--color-gray-300);
  padding: 2px 6px;
  text-align: center;
}

/* ===== 散题集底部粘贴占位 ===== */
.paste-placeholder {
  margin: 8px auto 12px;
  padding: 14px;
  border: 2px dashed var(--color-amber-border);
  background: var(--color-white);
  color: var(--color-amber-fg);
  text-align: center;
  border-radius: var(--radius-base);
  cursor: pointer;
  font-size: var(--text-md);
}
.paste-placeholder:hover {
  background: var(--color-amber-bg);
}

/* ===== 空 / 失败 / 加载态 ===== */
.bg-empty-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}
.bg-empty {
  padding: 60px 24px;
  text-align: center;
  color: var(--color-gray-400);
}
.bg-empty-icon {
  font-size: 32px;
  opacity: 0.5;
  margin-bottom: 8px;
}
.bg-empty-msg {
  font-size: var(--text-md);
}
.bg-empty-msg.err {
  color: var(--color-red-fg);
}
.bg-empty-sub {
  font-size: var(--text-sm);
  margin-top: 6px;
  color: var(--color-gray-400);
}
.bg-fail-del {
  margin-top: 14px;
  padding: 6px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--color-red-border);
  background: var(--color-white);
  color: var(--color-red-fg);
  font-size: var(--text-base);
  font-weight: 500;
  cursor: pointer;
}
.bg-fail-del:hover {
  background: var(--color-red-bg);
}
.empty-inline {
  padding: 20px;
  font-size: var(--text-base);
  color: var(--color-gray-400);
  text-align: center;
}

/* ===== 骨架屏 ===== */
.skeleton-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(max(330px, calc(50% - 5px)), 1fr));
  gap: 10px;
}
.skel-card {
  background: var(--color-white);
  border: 1px solid var(--color-gray-200);
  padding: 12px;
  border-radius: var(--radius-lg);
}
.skel-line {
  height: 10px;
  background: var(--color-gray-100);
  border-radius: var(--radius-sm);
  margin: 6px 0;
  animation: skel-pulse 1.4s ease-in-out infinite;
}
.skel-line.w-30 { width: 30%; }
.skel-line.w-50 { width: 50%; }
.skel-line.w-70 { width: 70%; }
.skel-line.w-90 { width: 90%; }
@keyframes skel-pulse {
  0%, 100% { opacity: 0.6; }
  50% { opacity: 1; }
}
</style>
