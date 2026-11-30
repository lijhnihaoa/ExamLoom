<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { pasteApi, type PreviewResult } from '../api/paste'
import { onEsc, offEsc } from '../utils/escBus'
import PasteQuestionPreview from './PasteQuestionPreview.vue'

const emit = defineEmits<{ close: []; done: [] }>()

onMounted(() => onEsc('paste-dialog', () => emit('close')))
onUnmounted(() => offEsc('paste-dialog'))

type Step = 'paste' | 'preview'
const step = ref<Step>('paste')

const pastedHtml = ref<string | null>(null)
const pastedText = ref<string | null>(null)
const pastedImages = ref<File[]>([])
const hasContent = ref(false)

const loading = ref(false)
const previewResult = ref<PreviewResult | null>(null)
const errorMessage = ref<string | null>(null)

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
  hasContent.value = !!(pastedHtml.value || pastedText.value || pastedImages.value.length)
}

async function onDocxFile(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  loading.value = true
  errorMessage.value = null
  try {
    previewResult.value = await pasteApi.previewFromDocx(file)
    step.value = 'preview'
  } catch (err: any) {
    errorMessage.value = err?.message || '上传失败'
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
    previewResult.value = await pasteApi.previewFromClipboard(
      pastedHtml.value, pastedText.value, pastedImages.value,
    )
    step.value = 'preview'
  } catch (err: any) {
    errorMessage.value = err?.message || '加工失败'
  } finally {
    loading.value = false
  }
}

async function onClose() {
  if (previewResult.value) {
    pasteApi.cancelPreview(previewResult.value.preview_id).catch(() => {})
  }
  emit('close')
}

function onBackToPaste() {
  if (previewResult.value) {
    pasteApi.cancelPreview(previewResult.value.preview_id).catch(() => {})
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
          class="paste-area"
          :class="{ filled: hasContent }"
          contenteditable="true"
          data-test="paste-area"
          @paste="onPaste"
        >
          <span v-if="!hasContent" class="placeholder">
            请在此处粘贴一道题<br>
            <small>支持 Word 片段、纯文本、图片（Ctrl+V）</small>
          </span>
          <span v-else class="filled-hint">
            ✓ 已粘贴内容{{ pastedImages.length ? `（含 ${pastedImages.length} 张图片）` : '' }}
          </span>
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
          @back="onBackToPaste"
          @done="emit('done')"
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
.paste-area {
  border: 2px dashed var(--color-gray-300); border-radius: var(--radius-md);
  background: var(--color-gray-25); padding: 36px 18px;
  min-height: 80px; text-align: center; color: var(--color-gray-400);
  line-height: 1.6;
  outline: none;
}
.paste-area.filled {
  border-color: var(--color-green-border); background: var(--color-green-bg);
  color: var(--color-green-fg);
}
.paste-area .placeholder small { color: var(--color-gray-300); font-size: var(--text-sm); }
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
