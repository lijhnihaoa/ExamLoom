<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useProjects } from '../stores/projects'
import { onEsc, offEsc } from '../utils/escBus'

const emit = defineEmits<{ close: [] }>()
const projects = useProjects()

onMounted(() => onEsc('export-dialog', () => emit('close')))
onUnmounted(() => offEsc('export-dialog'))
// 每种格式 → 后端 format 参数、下载后缀名、按钮文案。
// PDF 后端优先 LibreOffice 高保真（矢量公式），不可用时自动回退 WeasyPrint。
// 一格式一按钮、各自独立下载：一次点击只触发一个下载，避免浏览器对
// 「单次手势多文件下载」的拦截。
const FMT = {
  pdf: { param: 'pdf', ext: 'pdf', label: 'PDF' },
  docx: { param: 'docx', ext: 'docx', label: 'Word (.docx)' },
} as const
type Fmt = keyof typeof FMT
const FMT_ORDER = ['pdf', 'docx'] as const
const baseName = projects.current?.name || 'paper'
const today = (() => {
  const d = new Date()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${m}-${day}`
})()
const filename = ref(`${baseName}-${today}`)  // 不带后缀,导出时按格式拼
const busyFmt = ref<Fmt | null>(null)  // 正在下载哪种格式（null=空闲）
const error = ref('')

async function download(fmt: Fmt) {
  if (!projects.currentId || busyFmt.value) return
  const m = FMT[fmt]
  busyFmt.value = fmt
  error.value = ''
  try {
    const base = import.meta.env.DEV ? 'http://localhost:4100' : ''
    const params = new URLSearchParams({ format: m.param })
    if (projects.hideAnswers) params.set('hide_answers', 'true')
    const url = `${base}/api/projects/${projects.currentId}/export?${params}`
    const resp = await fetch(url, { method: 'POST' })
    if (!resp.ok) throw new Error(`${fmt}: ${resp.status} ${await resp.text()}`)
    const blob = await resp.blob()
    const a = document.createElement('a')
    const href = URL.createObjectURL(blob)
    a.href = href
    a.download = `${filename.value}.${m.ext}`
    a.click()
    // 延后释放,避免在浏览器开始读取 blob 前就 revoke 导致下载被取消
    setTimeout(() => URL.revokeObjectURL(href), 10_000)
  } catch (e: unknown) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busyFmt.value = null
  }
}
</script>

<template>
  <div class="bd" @click.self="emit('close')">
    <div class="dlg">
      <h3>导出组卷</h3>
      <div class="row">
        <label>文件名：<input v-model="filename"></label>
      </div>
      <div class="row">
        <label>
          <input type="checkbox"
                 :checked="projects.hideAnswers"
                 @change="projects.setHideAnswers(($event.target as HTMLInputElement).checked)">
          隐藏答案（学生版，空白留作答）
        </label>
      </div>
      <div class="row dl-list">
        <div v-for="f in FMT_ORDER" :key="f" class="dl-item">
          <button class="dl-btn" :disabled="busyFmt !== null" @click="download(f)">
            {{ busyFmt === f ? '生成中…' : `下载 ${FMT[f].label}` }}
          </button>
          <span class="hint">{{ filename }}.{{ FMT[f].ext }}</span>
        </div>
      </div>
      <p v-if="error" class="err">{{ error }}</p>
      <div class="btns">
        <button @click="emit('close')">关闭</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.bd {
  position: fixed; inset: 0; background: rgba(15, 23, 42, 0.5);
  display: flex; align-items: center; justify-content: center;
  z-index: 1000;
}
.dlg {
  background: var(--color-white); padding: 20px 24px; border-radius: var(--radius-lg);
  min-width: 480px; box-shadow: var(--shadow-lg);
}
.dlg h3 { font-size: var(--text-lg); font-weight: 600; color: var(--color-gray-900); margin: 0 0 14px 0; }
.row { margin-bottom: 12px; color: var(--color-gray-700); font-size: var(--text-base); }
.row input[type="text"], .row input:not([type]) {
  padding: 5px 8px; border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-base); font-size: var(--text-base);
  outline: none; min-width: 220px;
}
.row input[type="text"]:focus, .row input:not([type]):focus { border-color: var(--color-primary-500); }
.hint { color: var(--color-gray-400); font-size: var(--text-base); }
.dl-list { display: flex; flex-direction: column; gap: 8px; }
.dl-item { display: flex; align-items: center; gap: 10px; }
.dl-btn {
  padding: 6px 14px; border-radius: var(--radius-md);
  font-size: var(--text-base); font-weight: 500; cursor: pointer; min-width: 200px;
  text-align: left;
  background: var(--color-primary-500); color: var(--color-white); border: 1px solid var(--color-primary-500);
  transition: background var(--transition-base), box-shadow var(--transition-base);
}
.dl-btn:hover { background: var(--color-primary-600); border-color: var(--color-primary-600); box-shadow: var(--shadow-sm); }
.dl-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.err { color: var(--color-red-fg); font-size: var(--text-base); }
.btns { display: flex; gap: 8px; justify-content: flex-end; margin-top: 12px; }
.btns button {
  padding: 5px 12px; border-radius: var(--radius-md);
  font-size: var(--text-base); font-weight: 500; cursor: pointer;
  transition: background var(--transition-base), box-shadow var(--transition-base);
  /* primary variant (last button = 开始导出) */
  background: var(--color-primary-500); color: var(--color-white); border: 1px solid var(--color-primary-500);
}
.btns button:hover { background: var(--color-primary-600); border-color: var(--color-primary-600); box-shadow: var(--shadow-sm); }
.btns button:disabled { opacity: 0.5; cursor: not-allowed; }
/* ghost variant: 取消按钮 */
.btns button:first-child {
  background: var(--color-white); color: var(--color-gray-600);
  border: 1px solid var(--color-gray-200);
}
.btns button:first-child:hover { background: var(--color-gray-50); box-shadow: none; }
</style>
