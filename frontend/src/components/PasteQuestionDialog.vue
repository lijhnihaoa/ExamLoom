<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { pasteApi, type PreviewResult } from '../api/paste'
import { onEsc, offEsc } from '../utils/escBus'
import PasteQuestionPreview from './PasteQuestionPreview.vue'

const emit = defineEmits<{ close: []; done: [] }>()

let unmounted = false
let confirmed = false
let cancelledPreviewId: string | null = null

function cancelPreviewOnce(previewId: string) {
  if (cancelledPreviewId === previewId) return
  cancelledPreviewId = previewId
  pasteApi.cancelPreview(previewId).catch(() => {})
}

onMounted(() => onEsc('paste-dialog', () => {
  onClose()
  return true
}))
onUnmounted(() => {
  unmounted = true
  offEsc('paste-dialog')
  if (!confirmed && previewResult.value) {
    cancelPreviewOnce(previewResult.value.preview_id)
  }
})

type Step = 'paste' | 'preview'
const step = ref<Step>('paste')

const pastedHtml = ref<string | null>(null)
const pastedText = ref<string | null>(null)
const pastedImages = ref<File[]>([])
const hasContent = ref(false)

const loading = ref(false)
const previewResult = ref<PreviewResult | null>(null)
const errorMessage = ref<string | null>(null)

const HTML_ENTITIES: Record<string, string> = {
  nbsp: ' ',
  lt: '<',
  gt: '>',
  amp: '&',
  quot: '"',
  apos: "'",
}

function decodeHtmlEntities(input: string): string {
  return input.replace(/&(#\d+|#x[0-9a-fA-F]+|[a-zA-Z]+);/g, (full, code: string) => {
    const lower = code.toLowerCase()
    if (lower in HTML_ENTITIES) return HTML_ENTITIES[lower]
    if (lower.startsWith('#x')) {
      const cp = Number.parseInt(lower.slice(2), 16)
      return Number.isFinite(cp) && cp > 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : full
    }
    if (lower.startsWith('#')) {
      const cp = Number.parseInt(lower.slice(1), 10)
      return Number.isFinite(cp) && cp > 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : full
    }
    return full
  })
}

/** 从剪贴板 HTML 纯字符扫描提取纯文本摘要，不经过 DOMParser/innerHTML 以彻底规避 DOM XSS 汇聚点。 */
function extractPlainTextFromHtml(html: string): string {
  let out = ''
  let i = 0
  const n = html.length
  const lowerHtml = html.toLowerCase()
  while (i < n) {
    if (html.charCodeAt(i) === 60 /* '<' */) {
      const gt = html.indexOf('>', i + 1)
      if (gt === -1) break
      const tagBody = lowerHtml.slice(i + 1, gt).trim()
      const tagName = tagBody.replace(/\/$/, '').trim().split(/\s+/, 1)[0]
      if (tagName === 'script' || tagName === 'style') {
        const closeNeedle = `</${tagName}`
        const closeIdx = lowerHtml.indexOf(closeNeedle, gt + 1)
        if (closeIdx === -1) break
        const closeGt = html.indexOf('>', closeIdx + closeNeedle.length)
        if (closeGt === -1) break
        i = closeGt + 1
        continue
      }
      if (
        tagName === 'br' ||
        tagName === '/p' ||
        tagName === '/div' ||
        tagName === '/li' ||
        tagName === '/tr'
      ) {
        out += '\n'
      }
      i = gt + 1
    } else {
      const nextLt = html.indexOf('<', i)
      if (nextLt === -1) {
        out += html.slice(i)
        break
      }
      out += html.slice(i, nextLt)
      i = nextLt
    }
  }
  return decodeHtmlEntities(out)
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{2,}/g, '\n')
    .trim()
}

const rawTextForPreview = computed(() => {
  if (pastedText.value) return pastedText.value
  if (pastedHtml.value) {
    return extractPlainTextFromHtml(pastedHtml.value)
  }
  return ''
})

function updateHasContent() {
  hasContent.value = !!(pastedHtml.value || (pastedText.value && pastedText.value.trim()) || pastedImages.value.length)
}

function onTextInput(e: Event) {
  const val = (e.target as HTMLTextAreaElement).value
  pastedText.value = val || null
  pastedHtml.value = null
  updateHasContent()
}

function onPaste(e: ClipboardEvent) {
  e.preventDefault()
  const dt = e.clipboardData
  if (!dt) return
  pastedHtml.value = dt.getData('text/html') || null
  pastedText.value = dt.getData('text/plain') || null
  pastedImages.value = []
  for (let i = 0; i < dt.files.length; i++) {
    pastedImages.value.push(dt.files[i])
  }
  updateHasContent()
}

function onDrop(e: DragEvent) {
  const dt = e.dataTransfer
  if (!dt) return
  const imgFiles: File[] = []
  for (let i = 0; i < dt.files.length; i++) {
    const f = dt.files[i]
    if (f.type.startsWith('image/') || /\.(png|jpe?g|gif|webp|bmp)$/i.test(f.name)) {
      imgFiles.push(f)
    }
  }
  const text = dt.getData('text/plain') || null
  const html = dt.getData('text/html') || null
  if (text !== null) pastedText.value = text
  if (html !== null) pastedHtml.value = html
  if (imgFiles.length) pastedImages.value = imgFiles
  updateHasContent()
}

async function onDocxFile(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  loading.value = true
  errorMessage.value = null
  try {
    const res = await pasteApi.previewFromDocx(file)
    if (unmounted) {
      cancelPreviewOnce(res.preview_id)
      return
    }
    cancelledPreviewId = null
    previewResult.value = res
    step.value = 'preview'
  } catch (err: any) {
    if (!unmounted) errorMessage.value = err?.message || '上传失败'
  } finally {
    loading.value = false
    input.value = ''
  }
}

async function onNext() {
  if (!hasContent.value || loading.value) return
  loading.value = true
  errorMessage.value = null
  try {
    const res = await pasteApi.previewFromClipboard(
      pastedHtml.value, pastedText.value, pastedImages.value,
    )
    if (unmounted) {
      cancelPreviewOnce(res.preview_id)
      return
    }
    cancelledPreviewId = null
    previewResult.value = res
    step.value = 'preview'
  } catch (err: any) {
    if (!unmounted) errorMessage.value = err?.message || '加工失败'
  } finally {
    loading.value = false
  }
}

function onClose() {
  if (!confirmed && previewResult.value) {
    cancelPreviewOnce(previewResult.value.preview_id)
  }
  emit('close')
}

function onDone() {
  confirmed = true
  previewResult.value = null
  emit('done')
}

function onBackToPaste() {
  if (previewResult.value) {
    cancelPreviewOnce(previewResult.value.preview_id)
  }
  previewResult.value = null
  pastedHtml.value = null
  pastedText.value = null
  pastedImages.value = []
  hasContent.value = false
  errorMessage.value = null
  step.value = 'paste'
}
</script>

<template>
  <div class="overlay" @click.self="onClose">
    <div class="modal">
      <div class="title-bar">
        <b>粘贴新题</b>
        <span class="step-label">
          {{ step === 'paste' ? '步骤 1 / 2 · 粘贴' : '步骤 2 / 2 · 校对加工结果' }}
        </span>
        <span class="grow"></span>
        <button class="close" @click="onClose">✕</button>
      </div>

      <div v-if="step === 'paste'" class="step-paste">
        <div
          class="paste-area-wrap"
          :class="{ filled: hasContent }"
          @dragover.prevent
          @drop.prevent="onDrop"
        >
          <textarea
            class="paste-area"
            :value="pastedText ?? ''"
            rows="4"
            placeholder="请在此处输入或粘贴一道题（支持 Word 片段、纯文本、图片 Ctrl+V）"
            data-test="paste-area"
            @input="onTextInput"
            @paste="onPaste"
          ></textarea>
          <div v-if="hasContent" class="filled-hint">
            ✓ 已粘贴内容{{ pastedImages.length ? `（含 ${pastedImages.length} 张图片）` : '' }}
          </div>
        </div>
        <div class="docx-alt">
          或
          <label class="docx-link">
            选择 .docx 文件加工 →
            <input type="file" accept=".docx" @change="onDocxFile" hidden>
          </label>
          <small class="hint">（适合公式特别复杂的题）</small>
        </div>
        <div class="footer">
          <span class="caption">粘贴后自动识别题型 · 自动剥离题号</span>
          <span class="grow"></span>
          <button
            class="next"
            :disabled="!hasContent || loading"
            data-test="next-step"
            @click="onNext"
          >
            {{ loading ? '加工中…' : '下一步 →' }}
          </button>
        </div>
        <div v-if="errorMessage" class="error">⚠ {{ errorMessage }}</div>
      </div>

      <div v-else class="step-preview">
        <PasteQuestionPreview
          v-if="previewResult"
          :result="previewResult"
          :raw-text="rawTextForPreview"
          @back="onBackToPaste"
          @done="onDone"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
.overlay {
  position: fixed; inset: 0;
  background: rgba(15, 23, 42, 0.5);
  display: flex; align-items: center; justify-content: center;
  z-index: 1000;
}
.modal {
  background: var(--color-white); border-radius: var(--radius-lg); width: 560px;
  max-height: 80vh; padding: 18px; display: flex; flex-direction: column;
  box-shadow: var(--shadow-lg);
}
.title-bar {
  display: flex; align-items: center;
  border-bottom: 1px solid var(--color-gray-200); padding-bottom: 10px; margin-bottom: 14px;
}
.title-bar b { font-size: var(--text-lg); font-weight: 600; color: var(--color-gray-900); }
.step-label { margin-left: 10px; color: var(--color-gray-400); font-size: var(--text-base); }
.grow { flex: 1; }
.close {
  background: transparent; border: 0; cursor: pointer;
  font-size: 16px; color: var(--color-gray-400);
  transition: color var(--transition-base);
}
.close:hover { color: var(--color-gray-700); }
.paste-area-wrap {
  border: 2px dashed var(--color-gray-300); border-radius: var(--radius-md);
  background: var(--color-gray-25); padding: 12px;
  transition: border-color var(--transition-base), background var(--transition-base);
}
.paste-area-wrap.filled {
  border-color: var(--color-green-border); background: var(--color-green-bg);
}
.paste-area {
  width: 100%; box-sizing: border-box;
  border: 0; background: transparent; resize: vertical;
  min-height: 92px; color: var(--color-gray-800, var(--color-gray-700));
  font-family: inherit; font-size: var(--text-md); line-height: 1.6;
  outline: none;
}
.paste-area::placeholder { color: var(--color-gray-400); }
.filled-hint {
  margin-top: 6px; font-size: var(--text-sm);
  color: var(--color-green-fg); text-align: right;
}
.docx-alt { margin-top: 8px; font-size: var(--text-base); color: var(--color-gray-500); }
/* amber variant: 选 .docx 文件入口 */
.docx-link {
  display: inline-block; padding: 2px 8px;
  background: var(--color-amber-bg); color: var(--color-amber-fg);
  border: 1px solid var(--color-amber-border); border-radius: var(--radius-sm);
  font-size: var(--text-base); font-weight: 500;
  text-decoration: none; cursor: pointer;
  transition: background var(--transition-base);
}
.docx-link:hover { background: #fde68a; }
.hint { color: var(--color-gray-400); margin-left: 6px; font-size: var(--text-sm); }
.footer { margin-top: 18px; display: flex; align-items: center; }
.caption { color: var(--color-gray-400); font-size: var(--text-sm); }
/* primary variant: 下一步按钮 */
.next {
  background: var(--color-primary-500); color: var(--color-white);
  border: 1px solid var(--color-primary-500);
  padding: 5px 12px; border-radius: var(--radius-md);
  cursor: pointer; font-size: var(--text-base); font-weight: 500;
  transition: background var(--transition-base), box-shadow var(--transition-base);
}
.next:hover { background: var(--color-primary-600); border-color: var(--color-primary-600); box-shadow: var(--shadow-sm); }
.next:disabled { opacity: 0.5; cursor: not-allowed; }
/* ghost variant: alt 按钮 */
.alt {
  background: var(--color-white); border: 1px solid var(--color-gray-200);
  color: var(--color-gray-600);
  padding: 5px 12px; border-radius: var(--radius-md); cursor: pointer;
  font-size: var(--text-base); font-weight: 500;
  transition: background var(--transition-base);
}
.alt:hover { background: var(--color-gray-50); }
.error { margin-top: 10px; color: var(--color-red-fg); font-size: var(--text-base); }
.step-preview { overflow: auto; }
</style>
