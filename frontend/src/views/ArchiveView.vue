<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ArchiveList from '../components/ArchiveList.vue'
import { papersApi, type Paper } from '../api/papers'
import { projectsApi, type Project } from '../api/projects'
import { usePapers } from '../stores/papers'
import { useProjects } from '../stores/projects'
import { groupByRecency } from '../utils/groupByRecency'

// 数据驱动页签。下载记录等查询类记录将来作为独立 spec 追加为新页签。
const TABS = [
  { key: 'papers', label: '归档·试卷' },
  { key: 'projects', label: '归档·组卷' },
] as const
type TabKey = typeof TABS[number]['key']

const route = useRoute()
const router = useRouter()
const papers = usePapers()
const projects = useProjects()

function initialTab(): TabKey {
  const t = route.query.tab
  return typeof t === 'string' && TABS.some(x => x.key === t) ? (t as TabKey) : 'papers'
}
const activeTab = ref<TabKey>(initialTab())

// 各页签独立状态
const papersList = ref<Paper[]>([])
const projectsList = ref<Project[]>([])
const papersLoaded = ref(false)
const projectsLoaded = ref(false)
const loading = ref(false)
const query = ref('')
const errorMsg = ref<string | null>(null)

// 选择模式（批量恢复）；切页签时重置
const selectMode = ref(false)
const selectedIds = ref<Set<string>>(new Set())
const busy = ref(false)

async function loadActive() {
  query.value = ''
  if (activeTab.value === 'papers') {
    if (papersLoaded.value) return
    loading.value = true
    try { papersList.value = await papersApi.list(true); papersLoaded.value = true }
    catch { errorMsg.value = '加载已归档试卷失败' }
    finally { loading.value = false }
  } else {
    if (projectsLoaded.value) return
    loading.value = true
    try { projectsList.value = await projectsApi.list(true); projectsLoaded.value = true }
    catch { errorMsg.value = '加载已归档组卷失败' }
    finally { loading.value = false }
  }
}

async function switchTab(key: TabKey) {
  if (key === activeTab.value) return
  activeTab.value = key
  exitSelect()
  await loadActive()
}

const labelOf = computed(() =>
  activeTab.value === 'papers'
    ? (p: Paper) => p.filename
    : (p: Project) => p.name)
const showExport = computed(() => activeTab.value === 'projects')

function matchQuery<T>(list: T[], label: (i: T) => string): T[] {
  const q = query.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(i => label(i).toLowerCase().includes(q))
}

const groups = computed(() => {
  if (activeTab.value === 'papers') {
    const filtered = matchQuery(papersList.value, p => p.filename)
    return groupByRecency(filtered, p => p.created_at ?? 0)
  }
  const filtered = matchQuery(projectsList.value, p => p.name)
  return groupByRecency(filtered, p => p.created_at)
})

async function restore(id: string) {
  try {
    if (activeTab.value === 'papers') {
      await papers.unarchive(id)
      papersList.value = papersList.value.filter(p => p.id !== id)
    } else {
      await projects.unarchive(id)
      projectsList.value = projectsList.value.filter(p => p.id !== id)
    }
  } catch {
    errorMsg.value = '恢复失败'
  }
}

async function exportItem(item: Project, format: 'pdf' | 'docx' = 'pdf') {
  try {
    let hideAnswers = false
    try {
      hideAnswers = localStorage.getItem(`hideAnswers:${item.id}`) === '1'
    } catch {
      hideAnswers = false
    }
    if (hideAnswers) {
      await projectsApi.downloadExport(item.id, item.name, format, true)
    } else {
      await projectsApi.downloadExport(item.id, item.name, format)
    }
  } catch (e) {
    errorMsg.value = `导出「${item.name}」失败：${e instanceof Error ? e.message : String(e)}`
  }
}

function enterSelect() { selectMode.value = true; selectedIds.value = new Set() }
function exitSelect() { selectMode.value = false; selectedIds.value = new Set() }
function toggleSelect(id: string) {
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id); else next.add(id)
  selectedIds.value = next
}
async function batchRestore() {
  if (!selectedIds.value.size) return
  busy.value = true
  const ids = [...selectedIds.value]
  await Promise.allSettled(ids.map(id => restore(id)))
  busy.value = false
  exitSelect()
}

onMounted(loadActive)
</script>

<template>
  <div class="archive-view">
    <header class="av-head">
      <button class="av-back" @click="router.push('/')">← 返回</button>
      <h2 class="av-title">记录中心</h2>
    </header>

    <nav class="av-tabs">
      <button v-for="t in TABS" :key="t.key"
              class="av-tab" :class="{ active: t.key === activeTab }"
              @click="switchTab(t.key)">{{ t.label }}</button>
    </nav>

    <div class="av-search">
      <input v-model="query" placeholder="搜索已归档…" />
    </div>

    <p v-if="errorMsg" class="av-err" @click="errorMsg = null">{{ errorMsg }}</p>

    <div class="av-body">
      <ArchiveList
        :groups="groups" :loading="loading" :select-mode="selectMode"
        :selected-ids="selectedIds" :label-of="labelOf" :show-export="showExport"
        @restore="restore" @export="exportItem($event, 'pdf')"
        @export-docx="exportItem($event, 'docx')" @toggle="toggleSelect" />
    </div>

    <footer class="av-foot">
      <template v-if="selectMode">
        <button class="av-fbtn" :disabled="!selectedIds.size || busy" @click="batchRestore">
          恢复 {{ selectedIds.size }}
        </button>
        <button class="av-fbtn" :disabled="busy" @click="exitSelect">退出</button>
      </template>
      <template v-else>
        <button class="av-fbtn" :disabled="!groups.length" @click="enterSelect">☑ 批量恢复</button>
      </template>
    </footer>
  </div>
</template>

<style scoped>
.archive-view {
  height: 100vh; display: flex; flex-direction: column;
  max-width: 880px; margin: 0 auto; background: var(--color-white);
}
.av-head { display: flex; align-items: center; gap: 14px; padding: 14px 18px; border-bottom: 1px solid var(--color-gray-200); }
.av-back {
  padding: 5px 12px; border: 1px solid var(--color-gray-200); border-radius: var(--radius-md);
  background: var(--color-white); color: var(--color-gray-700); font-size: var(--text-md); cursor: pointer;
}
.av-back:hover { background: var(--color-gray-50); }
.av-title { margin: 0; font-size: var(--text-lg); font-weight: 600; color: var(--color-gray-900); }
.av-tabs { display: flex; gap: 4px; padding: 10px 18px 0; border-bottom: 1px solid var(--color-gray-100); }
.av-tab {
  padding: 8px 16px; border: 0; border-bottom: 2px solid transparent;
  background: transparent; color: var(--color-gray-500); font-size: var(--text-md); font-weight: 500; cursor: pointer;
}
.av-tab.active { color: var(--color-primary-700); border-bottom-color: var(--color-primary-500); }
.av-search { padding: 12px 18px 6px; }
.av-search input {
  width: 100%; box-sizing: border-box; padding: 7px 10px;
  border: 1px solid var(--color-gray-200); border-radius: var(--radius-base); font-size: var(--text-base); outline: none;
}
.av-search input:focus { border-color: var(--color-primary-500); }
.av-err { margin: 0 18px; padding: 6px 10px; color: var(--color-red-fg); background: var(--color-red-bg); border-radius: var(--radius-base); font-size: var(--text-sm); cursor: pointer; }
.av-body { flex: 1; overflow: auto; padding: 0 12px; }
.av-foot { display: flex; gap: 8px; padding: 10px 18px; border-top: 1px solid var(--color-gray-200); }
.av-fbtn {
  padding: 7px 14px; border: 1px solid var(--color-gray-200); border-radius: var(--radius-base);
  background: var(--color-white); color: var(--color-gray-700); font-size: var(--text-sm); cursor: pointer;
}
.av-fbtn:hover:not(:disabled) { background: var(--color-gray-50); }
.av-fbtn:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
