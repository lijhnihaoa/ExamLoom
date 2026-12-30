<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { usePapers } from '../stores/papers'
import { onEsc, offEsc } from '../utils/escBus'
import InlineError from './InlineError.vue'

const emit = defineEmits<{ close: [] }>()
const store = usePapers()
const errorMsg = ref<string | null>(null)

const uploading = ref(false)
let unmounted = false

onMounted(() => onEsc('upload-dialog', () => {
  emit('close')
  return true
}))
onUnmounted(() => {
  unmounted = true
  offEsc('upload-dialog')
})

interface UploadRow {
  file: File
  size: number
}

const rows = ref<UploadRow[]>([])

function pick(e: Event) {
  if (uploading.value) return
  const input = e.target as HTMLInputElement
  if (!input.files) return
  const picked = Array.from(input.files)
  // PDF 收口：入口即拦下,引导转 docx,不让它进上传队列跑 40s 再产出错乱块。
  const pdfs = picked.filter(f => f.name.toLowerCase().endsWith('.pdf'))
  const docx = picked.filter(f => f.name.toLowerCase().endsWith('.docx'))
  rows.value = docx.map(f => ({ file: f, size: f.size }))
  errorMsg.value = pdfs.length
    ? `PDF 暂不支持：${pdfs.map(f => f.name).join('、')}。请在 Word 中打开后「另存为 .docx」再上传。`
    : null
}

function fmtSize(b: number): string {
  if (b < 1024) return `${b} B`
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`
  return `${(b / 1024 / 1024).toFixed(2)} MB`
}

function go() {
  if (!rows.value.length || uploading.value) return
  uploading.value = true
  errorMsg.value = null
  const currentRows = [...rows.value]
  let firstNewId: string | null = null
  const failures: string[] = []
  const failedRows: UploadRow[] = []
  const tasks = currentRows.map(r =>
    store.upload(r.file).then(result => {
      if (!result.reused && firstNewId === null) firstNewId = result.id
    }).catch((e: unknown) => {
      const msg = e instanceof Error ? e.message : String(e)
      failures.push(`${r.file.name}: ${msg}`)
      failedRows.push(r)
    })
  )
  Promise.allSettled(tasks).then(() => {
    uploading.value = false
    if (failures.length > 0) {
      // 仅保留失败文件供一键重试，避免重复上传已成功文件
      rows.value = failedRows
      errorMsg.value = failures.length === 1
        ? `上传失败：${failures[0]}`
        : `上传失败：${failures.length} 个文件\n${failures.join('\n')}`
      return
    }
    if (unmounted) return
    // 全部成功且弹窗仍打开：自动接管 + 关闭弹窗
    if (firstNewId) store.select(firstNewId)
    emit('close')
  })
}
</script>

<template>
  <div class="backdrop" @click.self="emit('close')">
    <div class="dlg">
      <h3>上传试卷</h3>
      <InlineError v-if="errorMsg" :message="errorMsg" :duration="0" @dismiss="errorMsg = null" />
      <div class="picker">
        <label class="picker-btn" :class="{ disabled: uploading }">
          选择文件…
          <input type="file" multiple accept=".docx" :disabled="uploading" @change="pick">
        </label>
        <span v-if="rows.length" class="picker-count">已选 {{ rows.length }} 个</span>
        <span v-else class="picker-hint">支持 .docx，可多选</span>
      </div>

      <div v-if="rows.length" class="rows">
        <div v-for="(r, i) in rows" :key="i" class="row">
          <span class="name">📄 {{ r.file.name }}</span>
          <span class="size">{{ fmtSize(r.size) }}</span>
        </div>
      </div>

      <div class="btns">
        <button @click="emit('close')">取消</button>
        <button :disabled="!rows.length || uploading" @click="go">
          {{ uploading ? '上传中…' : '开始上传' }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.backdrop {
  position: fixed; inset: 0; background: rgba(15, 23, 42, 0.5);
  display: flex; align-items: center; justify-content: center;
  z-index: 1000;
}
.dlg {
  background: var(--color-white); padding: 20px 24px; border-radius: var(--radius-lg);
  min-width: 480px; max-width: 640px;
  box-shadow: var(--shadow-lg);
}
.dlg h3 { font-size: var(--text-lg); font-weight: 600; color: var(--color-gray-900); margin: 0 0 14px 0; }
.picker { display: flex; align-items: center; gap: 10px; }
.picker-btn {
  display: inline-block; padding: 5px 12px; cursor: pointer;
  background: var(--color-white); color: var(--color-gray-600);
  border: 1px solid var(--color-gray-200); border-radius: var(--radius-md);
  font-size: var(--text-base); font-weight: 500;
  transition: background var(--transition-base);
}
.picker-btn:hover { background: var(--color-gray-50); }
.picker-btn.disabled { opacity: 0.5; cursor: not-allowed; pointer-events: none; }
.picker-btn input { display: none; }
.picker-count { color: var(--color-gray-900); font-weight: 500; font-size: var(--text-md); }
.picker-hint { color: var(--color-gray-500); font-size: var(--text-base); }
.rows { margin: 12px 0; max-height: 320px; overflow: auto; }
.row {
  padding: 6px 0; border-bottom: 1px solid var(--color-gray-200);
  display: flex; justify-content: space-between; font-size: var(--text-md);
}
.row:last-child { border-bottom: 0; }
.name { color: var(--color-gray-900); font-weight: 500; word-break: break-all; }
.size { color: var(--color-gray-600); font-size: var(--text-base); flex-shrink: 0; margin-left: 8px; }
.btns { display: flex; gap: 8px; justify-content: flex-end; margin-top: 14px; }
.btns button {
  padding: 5px 12px; border-radius: var(--radius-md);
  font-size: var(--text-base); font-weight: 500; cursor: pointer;
  transition: background var(--transition-base), box-shadow var(--transition-base);
  /* primary variant (last button = 开始上传) */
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
