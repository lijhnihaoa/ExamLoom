<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { usePapers } from '../stores/papers'
import { useProjects } from '../stores/projects'
import { useUI } from '../stores/ui'
import { onEsc, offEsc } from '../utils/escBus'
import { groupByRecency } from '../utils/groupByRecency'
import Skeleton from './Skeleton.vue'
import InlineError from './InlineError.vue'
import type { Paper } from '../api/papers'

const store = usePapers()
const projects = useProjects()
const ui = useUI()
const router = useRouter()
const loading = ref(true)
const query = ref('')
const errorMsg = ref<string | null>(null)
const collapsedGroups = ref<Set<string>>(new Set())

onMounted(() => {
  store.refresh().finally(() => { loading.value = false })
  onEsc('paper-list-select', () => {
    if (!selectMode.value || busy.value) return false
    exitSelect()
    return true
  })
})
onUnmounted(() => {
  offEsc('paper-list-select')
  if (selectMode.value) ui.paperListSelecting = false
})

function matchQuery(list: Paper[], keepScratch: boolean): Paper[] {
  const q = query.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(p => p.filename.toLowerCase().includes(q) || (keepScratch && p.id === 'scratchpad'))
}

// 活跃试卷：散题集置顶，其余按上传时间(created_at)分到 今天/本周/本月/更早。
const scratchPapers = computed(() => matchQuery(store.papers, true).filter(p => p.id === 'scratchpad'))
const activeGroups = computed(() =>
  groupByRecency(matchQuery(store.papers, true).filter(p => p.id !== 'scratchpad'), p => p.created_at ?? 0))

function goArchive() {
  router.push('/archive?tab=papers')
}

async function archivePaper(p: Paper) {
  try {
    await store.archive(p.id)
  } catch {
    errorMsg.value = `归档「${p.filename}」失败`
  }
}

async function deletePaper(p: Paper) {
  let warn = `确认删除「${p.filename}」？`
  try {
    const used = await store.usage(p.id)
    if (used > 0) {
      warn = `「${p.filename}」有题块被 ${used} 个组卷引用，删除后这些组卷将缺题。\n仍要删除？`
    }
  } catch { /* 查不到就退化为普通确认 */ }
  if (!confirm(warn)) return
  try {
    await store.remove(p.id)
    if (projects.currentId) {
      try {
        await projects.reloadCurrentBlocks()
      } catch {
        // 刷新画布失败不阻塞删除结果
      }
    }
  } catch {
    errorMsg.value = `删除「${p.filename}」失败`
  }
}

const IN_PROGRESS = new Set([
  'uploading', 'queued', 'extracting', 'splitting', 'scoring',
  'formula_preview', 'store', 'structure_ready', 'preview_ready',
  'partial_ready', 'media_ready',
])

function statusTag(p: Paper): { label: string; variant: 'green' | 'amber' | 'red' | 'gray' } | null {
  if (p.id === 'scratchpad') return null
  const s = p.status
  if (s === 'failed') return { label: '解析失败', variant: 'red' }
  if (s === 'done' || s === 'ready') return { label: '已完成', variant: 'green' }
  if (s === 'queued') return { label: '待解析', variant: 'gray' }
  if (IN_PROGRESS.has(s)) return { label: '切分中', variant: 'amber' }
  return null
}

function fileIcon(p: Paper): string {
  if (p.id === 'scratchpad') return '📌'
  if (p.file_type === 'docx') return '📘'
  if (p.file_type === 'pdf_text' || p.file_type === 'pdf_scan') return '📕'
  return '📄'
}

function toggleGroup(key: string) {
  const next = new Set(collapsedGroups.value)
  if (next.has(key)) next.delete(key); else next.add(key)
  collapsedGroups.value = next
}

// ===== 保留：批量选择模式 =====
const selectMode = ref(false)
const selectedIds = ref<Set<string>>(new Set())
const busy = ref(false)
const selectablePapers = computed(() =>
  matchQuery(store.papers, false).filter(p => p.id !== 'scratchpad' && !p.id.startsWith('__pending__')))
const allSelected = computed(() =>
  selectablePapers.value.length > 0 &&
  selectablePapers.value.every(p => selectedIds.value.has(p.id)))

// 搜索词变化时移除已不可见的勾选项，避免全选/批量删除误操作隐藏试卷
watch(query, () => {
  if (!selectedIds.value.size) return
  const visible = new Set(selectablePapers.value.map(p => p.id))
  const next = new Set([...selectedIds.value].filter(id => visible.has(id)))
  if (next.size !== selectedIds.value.size) selectedIds.value = next
})

function isSelectable(p: Paper): boolean {
  return p.id !== 'scratchpad' && !p.id.startsWith('__pending__')
}

function enterSelect() {
  selectMode.value = true
  ui.paperListSelecting = true
}
function exitSelect() {
  selectMode.value = false
  selectedIds.value = new Set()
  ui.paperListSelecting = false
}
function toggleSelect(id: string) {
  if (id === 'scratchpad' || id.startsWith('__pending__')) return
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id); else next.add(id)
  selectedIds.value = next
}
function toggleSelectAll() {
  selectedIds.value = allSelected.value
    ? new Set()
    : new Set(selectablePapers.value.map(p => p.id))
}
async function batchDelete() {
  if (!selectedIds.value.size) return
  const ids = [...selectedIds.value]
  // 删除护栏:查这些卷的题块被多少成品引用,删除会级联毁掉那些成品里的题。
  busy.value = true
  let usedCount = 0
  try {
    const counts = await Promise.all(ids.map(id => store.usage(id)))
    usedCount = counts.filter(c => c > 0).length
  } catch { /* 查不到就退化为普通确认 */ }
  busy.value = false
  const warn = usedCount > 0
    ? `其中 ${usedCount} 份的题块已用于成品，删除后这些成品将缺题，建议改为「归档」。\n仍要删除 ${ids.length} 份试卷？`
    : `确认删除 ${ids.length} 份试卷？引用了这些试卷题块的组卷画布内容会被清除。`
  if (!confirm(warn)) return
  busy.value = true
  const results = await Promise.allSettled(ids.map(id => store.remove(id)))
  if (results.some(r => r.status === 'fulfilled') && projects.currentId) {
    try {
      await projects.reloadCurrentBlocks()
    } catch {
      // 刷新画布失败不阻塞删除结果提示
    }
  }
  busy.value = false
  exitSelect()
  const failed = results.filter(r => r.status === 'rejected').length
  if (failed) errorMsg.value = `${ids.length - failed} 个删除成功，${failed} 个失败`
}

async function batchArchive() {
  if (!selectedIds.value.size) return
  const ids = [...selectedIds.value]
  busy.value = true
  const results = await Promise.allSettled(ids.map(id => store.archive(id)))
  busy.value = false
  exitSelect()
  const failed = results.filter(r => r.status === 'rejected').length
  if (failed) errorMsg.value = `${ids.length - failed} 份已归档，${failed} 份失败`
}

function handleClick(p: Paper) {
  if (selectMode.value) {
    if (!busy.value && isSelectable(p)) toggleSelect(p.id)
    return
  }
  store.select(p.id)
}
</script>

<template>
  <div class="pl">
    <InlineError v-if="errorMsg" :message="errorMsg" @dismiss="errorMsg = null" />

    <div class="pl-head">
      <span class="ttl">试卷</span>
      <span v-if="selectMode" class="head-hint">选 {{ selectedIds.size }} 份</span>
    </div>

    <div class="pl-search">
      <input v-model="query" placeholder="搜索试卷…" />
    </div>

    <!-- 活跃试卷视图 -->
    <div class="pl-body">
      <Skeleton v-if="loading" :count="3" :lines="2" :tag="true" />

      <template v-else>
        <!-- 散题集置顶 -->
        <div v-if="scratchPapers.length" class="scratch-zone">
          <div v-for="p in scratchPapers" :key="p.id"
               class="paper scratchpad"
               :class="{ selected: store.selectedId === p.id }"
               @click="handleClick(p)">
            <div class="row">
              <span class="ic">{{ fileIcon(p) }}</span>
              <span class="title">{{ p.filename }}</span>
            </div>
          </div>
        </div>

        <!-- 按上传时间分组 -->
        <template v-for="g in activeGroups" :key="g.key">
          <div class="group" @click="toggleGroup(g.key)">
            <svg class="caret" :class="{ collapsed: collapsedGroups.has(g.key) }"
                 width="10" height="10" viewBox="0 0 12 12">
              <path d="M4 2 L8 6 L4 10" stroke="currentColor" stroke-width="1.6"
                    fill="none" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <span>{{ g.label }}</span>
            <span class="count">{{ g.items.length }}</span>
          </div>
          <template v-if="!collapsedGroups.has(g.key)">
            <div v-for="p in g.items" :key="p.id"
                 class="paper"
                 :class="{ selected: store.selectedId === p.id, failed: p.status === 'failed' }"
                 @click="handleClick(p)">
              <input v-if="selectMode && isSelectable(p)" type="checkbox" class="sel-cb"
                     :disabled="busy"
                     :checked="selectedIds.has(p.id)" @click.stop
                     @change="toggleSelect(p.id)" />
              <div class="row">
                <span class="ic">{{ fileIcon(p) }}</span>
                <span class="title" :title="p.filename">{{ p.filename }}</span>
                <button v-if="!selectMode && p.status === 'failed'" class="card-act danger always-visible"
                        title="删除失败试卷"
                        @click.stop="deletePaper(p)">删除</button>
                <button v-if="!selectMode" class="card-act" title="归档(从试卷栏收起,不删)"
                        @click.stop="archivePaper(p)">归档</button>
              </div>
              <div v-if="statusTag(p)" class="meta">
                <span class="tag" :class="statusTag(p)!.variant">
                  {{ statusTag(p)!.label }}<template v-if="statusTag(p)!.variant === 'amber'">
                    {{ p.progress != null ? ` ${p.progress}%` : '' }}
                  </template>
                </span>
              </div>
              <div v-if="statusTag(p)?.variant === 'amber'" class="progress">
                <i :style="{ width: (p.progress ?? 0) + '%' }"></i>
              </div>
              <small v-if="p.status === 'failed' && p.error_message" class="err">⚠ {{ p.error_message }}</small>
            </div>
          </template>
        </template>

        <div v-if="!store.papers.length" class="empty">尚未导入试卷</div>
      </template>
    </div>

    <!-- 底部操作条:带文字,新手可见可懂 -->
    <div class="pl-foot" :class="{ selecting: selectMode }">
      <template v-if="selectMode">
        <button class="fbtn" :disabled="busy" @click="toggleSelectAll">
          {{ allSelected ? '取消全选' : '全选' }}
        </button>
        <button class="fbtn" :disabled="!selectedIds.size || busy" @click="batchArchive">
          归档{{ selectedIds.size ? ` ${selectedIds.size}` : '' }}
        </button>
        <button class="fbtn danger" :disabled="!selectedIds.size || busy" @click="batchDelete">
          删除{{ selectedIds.size ? ` ${selectedIds.size}` : '' }}
        </button>
        <button class="fbtn" :disabled="busy" @click="exitSelect">退出</button>
      </template>
      <template v-else>
        <button class="fbtn" @click="goArchive">🗄 已归档</button>
        <button class="fbtn" :disabled="!store.papers.length" @click="enterSelect">☑ 批量管理</button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.pl { height: 100%; display: flex; flex-direction: column; font-family: var(--font-sans); }

.pl-head {
  /* 右侧给折叠按钮(Home.vue .rail-collapse)留位 */
  padding: 10px 46px 8px 12px;
  border-bottom: 1px solid var(--color-gray-100);
  display: flex; align-items: baseline; gap: 8px;
}
.pl-head .ttl { font-size: var(--text-base); font-weight: 600; color: var(--color-gray-900); }
.pl-head .head-hint { font-size: var(--text-xs); color: var(--color-primary-600); }

.pl-search { padding: 8px 10px; border-bottom: 1px solid var(--color-gray-100); }
.pl-search input {
  width: 100%; box-sizing: border-box;
  padding: 5px 8px;
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-base);
  font-size: var(--text-base); outline: none;
}
.pl-search input:focus { border-color: var(--color-primary-500); }

.pl-body { padding: 4px; overflow: auto; flex: 1; }

/* 底部操作条:带文字的明确入口,避免新手看不懂的裸图标 */
.pl-foot {
  display: flex; gap: 6px; flex-wrap: wrap;
  padding: 8px 10px;
  border-top: 1px solid var(--color-gray-100);
  background: var(--color-gray-50);
}
.pl-foot .fbtn {
  flex: 1 1 0; min-width: 0; white-space: nowrap;
  padding: 5px 8px; font-size: var(--text-sm); font-weight: 500;
  background: var(--color-white); border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-base); color: var(--color-gray-700); cursor: pointer;
  transition: background var(--transition-base);
}
.pl-foot .fbtn.wide { flex-basis: 100%; }
.pl-foot .fbtn:hover:not(:disabled) { background: var(--color-gray-100); color: var(--color-gray-900); }
.pl-foot .fbtn.danger { color: #b91c1c; border-color: var(--color-red-border); }
.pl-foot .fbtn.danger:hover:not(:disabled) { background: var(--color-red-bg); }
.pl-foot .fbtn:disabled { opacity: 0.5; cursor: not-allowed; }

.group {
  padding: 8px 8px 2px;
  font-size: var(--text-xs); font-weight: 600;
  color: var(--color-gray-500);
  text-transform: uppercase; letter-spacing: 0.6px;
  display: flex; align-items: center; gap: 4px; cursor: pointer;
}
.group .caret { color: var(--color-gray-400); transition: transform var(--transition-base); }
.group .caret:not(.collapsed) { transform: rotate(90deg); }
.group .count { color: var(--color-gray-400); font-weight: 500; margin-left: auto; font-variant-numeric: tabular-nums; }

.scratch-zone {
  padding: 4px 0 6px;
  border-bottom: 1px solid var(--color-gray-100);
  margin-bottom: 4px;
}

.paper {
  margin: 2px 4px 4px;
  padding: 8px 10px;
  background: var(--color-white);
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: var(--transition-base);
  position: relative;
}
.paper:hover { background: var(--color-gray-50); border-color: var(--color-gray-300); }
.paper.selected { background: var(--color-primary-50); border-color: var(--color-primary-500); }
.paper.selected .title { color: var(--color-primary-700); }
.paper.failed { background: #fff8f8; }

.paper.scratchpad { background: var(--color-amber-bg); border-color: var(--color-amber-border); }
.paper.scratchpad:hover { background: #fde68a; }
.paper.scratchpad.selected { background: #fde68a; border-color: var(--color-amber-fg); }
.paper.scratchpad.selected .title { color: var(--color-amber-fg); }

.sel-cb { position: absolute; left: 6px; top: 8px; }

.row { display: flex; align-items: center; gap: 6px; min-width: 0; }
.card-act {
  flex-shrink: 0; opacity: 0; transition: opacity var(--transition-base);
  padding: 1px 6px; font-size: var(--text-xs);
  background: var(--color-white); border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-sm); color: var(--color-gray-600); cursor: pointer;
}
.paper:hover .card-act,
.paper:focus-within .card-act,
.card-act.always-visible { opacity: 1; }
.card-act:hover { background: var(--color-gray-100); color: var(--color-gray-900); }
.card-act.danger { color: #b91c1c; border-color: var(--color-red-border); }
.card-act.danger:hover { background: var(--color-red-bg); color: #991b1b; }
.ic { font-size: 13px; flex-shrink: 0; }
.title {
  flex: 1; min-width: 0;
  font-size: var(--text-base); font-weight: 500; color: var(--color-gray-900);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.meta { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; margin-top: 4px; }

.tag {
  font-size: var(--text-xs); padding: 1px 6px;
  border-radius: var(--radius-sm); border: 1px solid transparent;
}
.tag.green { background: var(--color-green-bg); color: var(--color-green-fg); border-color: var(--color-green-border); }
.tag.amber { background: var(--color-amber-bg); color: var(--color-amber-fg); border-color: var(--color-amber-border); }
.tag.gray  { background: var(--color-gray-100); color: var(--color-gray-600); border-color: var(--color-gray-200); }
.tag.red   { background: var(--color-red-bg); color: var(--color-red-fg); border-color: var(--color-red-border); }

.progress {
  height: 2px; background: var(--color-gray-100); border-radius: 1px; overflow: hidden;
  margin-top: 4px;
}
.progress i { display: block; height: 100%; background: var(--color-amber-fg); transition: width 200ms ease; }

.err {
  display: block; margin-top: 4px;
  color: var(--color-red-fg); font-size: var(--text-xs);
}
.empty { color: var(--color-gray-400); text-align: center; padding: 30px 10px; font-size: var(--text-sm); }
</style>
