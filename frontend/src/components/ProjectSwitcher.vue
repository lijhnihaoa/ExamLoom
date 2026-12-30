<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useProjects } from '../stores/projects'
import { useUI } from '../stores/ui'
import { onEsc, offEsc } from '../utils/escBus'
import { groupByRecency } from '../utils/groupByRecency'

const projects = useProjects()
const ui = useUI()
const router = useRouter()
const open = ref(false)
const query = ref('')
const editingId = ref<string | null>(null)
const draft = ref('')
const editInput = ref<HTMLInputElement | HTMLInputElement[] | null>(null)
let cancellingEdit = false
let committingEdit = false

// 批量操作（镜像 PaperList 的选择模式）
const selectMode = ref(false)
const selectedIds = ref<Set<string>>(new Set())
const busy = ref(false)
const errorMsg = ref<string | null>(null)

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return projects.projects
  return projects.projects.filter(p => p.name.toLowerCase().includes(q))
})
// 按拼卷时间(created_at)分到 今天/本周/本月/更早
const groupedProjects = computed(() => groupByRecency(filtered.value, p => p.created_at))

const allSelected = computed(() =>
  filtered.value.length > 0 && filtered.value.every(p => selectedIds.value.has(p.id)))

function toggle() {
  if (ui.anyListSelecting) return
  open.value = !open.value
  if (!open.value) { query.value = ''; editingId.value = null }
}

function close() {
  open.value = false; query.value = ''; editingId.value = null
  selectMode.value = false; selectedIds.value = new Set()
}

async function select(id: string) {
  if (editingId.value === id) return
  await projects.select(id)
  close()
}

function goArchive() {
  close()
  router.push('/archive?tab=projects')
}

async function archive(id: string, name: string) {
  try {
    await projects.archive(id)
  } catch {
    errorMsg.value = `归档「${name}」失败`
  }
}

async function startEdit(p: { id: string; name: string }) {
  cancellingEdit = false
  committingEdit = false
  editingId.value = p.id
  draft.value = p.name
  await nextTick()
  // v-for 内的模板 ref 可能被收集成数组;取实际 input 元素再聚焦。
  const el = Array.isArray(editInput.value) ? editInput.value[0] : editInput.value
  el?.focus()
  el?.select()
}

function cancelEdit() {
  cancellingEdit = true
  editingId.value = null
}

async function commitEdit(id: string) {
  if (cancellingEdit || committingEdit || editingId.value !== id) {
    cancellingEdit = false
    return
  }
  committingEdit = true
  const trimmed = draft.value.trim()
  editingId.value = null
  try {
    if (trimmed && trimmed !== projects.projects.find(p => p.id === id)?.name) {
      await projects.rename(id, trimmed)
    }
  } finally {
    committingEdit = false
  }
}

async function remove(id: string, name: string) {
  if (!confirm(`确认删除组卷 "${name}"？画布内容将一并丢失。`)) return
  await projects.remove(id)
}

async function create() {
  // 建完不关下拉,直接进入该行内联改名 —— 免去"新建→重新打开→找到→点✏️"三步。
  await projects.create('未命名组卷')
  const id = projects.pendingEditId
  const p = id ? projects.projects.find(x => x.id === id) : null
  if (p) await startEdit(p)
}

function enterSelect() {
  selectMode.value = true
  selectedIds.value = new Set()
  editingId.value = null
}

function exitSelect() {
  selectMode.value = false
  selectedIds.value = new Set()
}

function toggleSelect(id: string) {
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id); else next.add(id)
  selectedIds.value = next
}

function toggleSelectAll() {
  selectedIds.value = allSelected.value
    ? new Set()
    : new Set(filtered.value.map(p => p.id))
}

async function batchDelete() {
  if (!selectedIds.value.size) return
  if (!confirm(`确认删除 ${selectedIds.value.size} 个组卷？画布内容将一并丢失。`)) return
  busy.value = true
  const ids = [...selectedIds.value]
  await Promise.allSettled(ids.map(id => projects.remove(id)))
  busy.value = false
  exitSelect()
  // 若当前组卷被删导致无选中,自动选回首个,避免栏位空着
  if (!projects.currentId && projects.projects.length) {
    await projects.select(projects.projects[0].id)
  }
}

// 批量归档（活跃视图）：前端循环调单端点,镜像 batchDelete。
async function batchArchive() {
  if (!selectedIds.value.size) return
  busy.value = true
  const ids = [...selectedIds.value]
  const results = await Promise.allSettled(ids.map(id => projects.archive(id)))
  busy.value = false
  exitSelect()
  const failed = results.filter(r => r.status === 'rejected').length
  if (failed) errorMsg.value = `${ids.length - failed} 个已归档，${failed} 个失败`
}

function handleClickOutside(e: MouseEvent) {
  if (!open.value) return
  const target = e.target as HTMLElement
  if (!target.closest('.project-switcher')) close()
}

onMounted(() => {
  // 启动/刷新时从后端拉取已持久化的项目列表（含选中首个项目并载入其画布）。
  // 缺这一步则项目仅存在于内存,刷新后整列消失。
  projects.refresh().catch(() => {})
  document.addEventListener('mousedown', handleClickOutside)
  onEsc('project-switcher', () => {
    if (!open.value) return false
    close()
    return true
  })
})
onUnmounted(() => {
  document.removeEventListener('mousedown', handleClickOutside)
  offEsc('project-switcher')
})
</script>

<template>
  <div class="project-switcher">
    <button class="trigger" :class="{ open }" :disabled="ui.anyListSelecting" @click="toggle">
      <span>📁</span>
      <span class="name">{{ projects.current?.name ?? '选择组卷' }}</span>
      <span class="caret">{{ open ? '▴' : '▾' }}</span>
    </button>

    <div v-if="open" class="dropdown">
      <div class="search">
        <input v-model="query" placeholder="搜索组卷…" />
      </div>

      <!-- 活跃视图 -->
      <div class="list">
        <template v-for="g in groupedProjects" :key="g.key">
        <div class="pg-group">{{ g.label }}<span class="pg-count">{{ g.items.length }}</span></div>
        <div v-for="p in g.items" :key="p.id"
             class="item" :class="{ current: !selectMode && p.id === projects.currentId }"
             @click="selectMode ? toggleSelect(p.id) : select(p.id)">
          <input v-if="selectMode" type="checkbox" class="sel-cb"
                 :checked="selectedIds.has(p.id)" :disabled="busy"
                 @click.stop="toggleSelect(p.id)" />
          <span v-else class="check">{{ p.id === projects.currentId ? '✓' : '' }}</span>
          <input v-if="editingId === p.id"
                 ref="editInput"
                 v-model="draft"
                 class="rename-input"
                 @click.stop
                 @keydown.enter.prevent="commitEdit(p.id)"
                 @keydown.esc.stop.prevent="cancelEdit"
                 @blur="commitEdit(p.id)" />
          <span v-else class="pname">{{ p.name }}</span>
          <span v-if="!selectMode" class="actions" @click.stop>
            <button class="ico" :disabled="ui.anyListSelecting"
                    @click="startEdit(p)" title="重命名">✏</button>
            <button class="ico" :disabled="ui.anyListSelecting"
                    @click="archive(p.id, p.name)" title="归档(从下拉收起,不删)">📥</button>
            <button class="ico danger" :disabled="ui.anyListSelecting"
                    @click="remove(p.id, p.name)" title="删除">🗑</button>
          </span>
        </div>
        </template>
      </div>

      <p v-if="errorMsg" class="err" @click="errorMsg = null">{{ errorMsg }}</p>

      <div class="footer">
        <template v-if="selectMode">
          <button class="mini sel-all" :disabled="busy" @click="toggleSelectAll">
            {{ allSelected ? '取消全选' : '全选' }}
          </button>
          <button class="mini bulk-archive" :disabled="!selectedIds.size || busy"
                  @click="batchArchive">归档 {{ selectedIds.size }}</button>
          <button class="mini danger bulk-del" :disabled="!selectedIds.size || busy"
                  @click="batchDelete">删除 {{ selectedIds.size }}</button>
          <button class="mini" :disabled="busy" @click="exitSelect">退出</button>
        </template>
        <template v-else>
          <button class="add" :disabled="ui.anyListSelecting" @click="create">＋ 新建组卷</button>
          <button class="bulk" :disabled="ui.anyListSelecting || !projects.projects.length"
                  @click="enterSelect" title="批量归档 / 删除组卷">批量</button>
          <button class="bulk" :disabled="ui.anyListSelecting"
                  @click="goArchive" title="查看已归档组卷">🗄</button>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.project-switcher { position: relative; }
.trigger {
  display: flex; align-items: center; gap: 6px;
  padding: 5px 10px;
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-md);
  background: var(--color-white);
  color: var(--color-gray-900);
  font-weight: 500;
  font-size: var(--text-md);
  transition: var(--transition-base);
  max-width: 240px;
}
.trigger:hover:not(:disabled) { background: var(--color-gray-50); }
.trigger:disabled { opacity: 0.5; cursor: not-allowed; }
.trigger.open { background: var(--color-primary-50); border-color: var(--color-primary-200); color: var(--color-primary-700); }
.trigger .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 160px; }
.trigger .caret { font-size: var(--text-xs); color: var(--color-gray-500); margin-left: 2px; }

.dropdown {
  /* 切换器现位于顶栏右侧：下拉右对齐、向左展开，避免 280px 宽溢出屏幕右缘 */
  position: absolute; top: calc(100% + 6px); right: 0; width: 280px;
  background: var(--color-white);
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  z-index: 100;
}
.search { padding: 8px; border-bottom: 1px solid var(--color-gray-100); }
.search input {
  width: 100%; box-sizing: border-box;
  padding: 5px 8px;
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-base);
  font-size: var(--text-base); outline: none;
}
.search input:focus { border-color: var(--color-primary-500); }

.list { max-height: 220px; overflow: auto; padding: 4px; }
.pg-group {
  padding: 6px 8px 2px; font-size: var(--text-xs); font-weight: 600;
  color: var(--color-gray-500); text-transform: uppercase; letter-spacing: 0.6px;
  display: flex; align-items: center;
}
.pg-count { margin-left: auto; color: var(--color-gray-400); font-weight: 500; font-variant-numeric: tabular-nums; }
.item {
  padding: 7px 10px;
  border-radius: var(--radius-base);
  display: flex; align-items: center; gap: 8px;
  cursor: pointer; color: var(--color-gray-900); font-size: var(--text-md);
}
.item:hover { background: var(--color-gray-100); }
.item.current { background: var(--color-primary-50); color: var(--color-primary-700); }
.check { font-size: var(--text-base); color: var(--color-primary-500); width: 12px; flex-shrink: 0; }
.pname { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rename-input {
  flex: 1;
  padding: 1px 5px;
  border: 1px solid var(--color-primary-500);
  border-radius: var(--radius-sm);
  font-size: var(--text-md); outline: none;
}
.actions { display: none; gap: 2px; }
.item:hover .actions,
.item:focus-within .actions { display: flex; }
.actions .ico {
  width: 22px; height: 22px; border: 0; background: transparent;
  border-radius: var(--radius-sm);
  display: flex; align-items: center; justify-content: center;
  color: var(--color-gray-500); font-size: 12px;
}
.actions .ico:hover { background: var(--color-gray-200); color: var(--color-gray-900); }
.actions .ico.danger:hover { background: var(--color-red-bg); color: var(--color-red-fg); }

.footer {
  padding: 6px; border-top: 1px solid var(--color-gray-100);
  display: flex; align-items: center; gap: 6px;
}
.add {
  flex: 1; padding: 7px;
  background: var(--color-white); border: 0;
  border-radius: var(--radius-base);
  text-align: left; color: var(--color-primary-700);
  font-weight: 500; font-size: var(--text-md);
}
.add:hover:not(:disabled) { background: var(--color-primary-50); }
.add:disabled { opacity: 0.5; cursor: not-allowed; }
.bulk {
  padding: 7px 10px; background: var(--color-white);
  border: 1px solid var(--color-gray-200); border-radius: var(--radius-base);
  color: var(--color-gray-600); font-size: var(--text-sm); white-space: nowrap;
}
.bulk:hover:not(:disabled) { background: var(--color-gray-50); color: var(--color-danger-600, #b42318); }
.bulk:disabled { opacity: 0.4; cursor: not-allowed; }
.mini {
  flex: 1; padding: 7px 6px; background: var(--color-white);
  border: 1px solid var(--color-gray-200); border-radius: var(--radius-base);
  color: var(--color-gray-700); font-size: var(--text-sm); white-space: nowrap;
}
.mini:hover:not(:disabled) { background: var(--color-gray-50); }
.mini.danger { color: var(--color-danger-600, #b42318); border-color: var(--color-danger-200, #fecdca); }
.mini.danger:hover:not(:disabled) { background: var(--color-danger-50, #fef3f2); }
.mini:disabled { opacity: 0.4; cursor: not-allowed; }
.sel-cb { width: 14px; height: 14px; flex-shrink: 0; cursor: pointer; }
.err {
  margin: 0; padding: 6px 10px; cursor: pointer;
  color: var(--color-red-fg); font-size: var(--text-sm);
  background: var(--color-red-bg); border-top: 1px solid var(--color-gray-100);
}
</style>
