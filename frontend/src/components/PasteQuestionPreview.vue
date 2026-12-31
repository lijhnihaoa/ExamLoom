<script setup lang="ts">
import { ref, computed } from 'vue'
import { pasteApi, type PreviewResult, type PasteDraft, type ConfirmSelectedBlock } from '../api/paste'

const props = defineProps<{ result: PreviewResult; rawText?: string }>()
const emit = defineEmits<{ back: []; done: [] }>()

type EditableDraft = PasteDraft & {
  editedText: string
  editedType: string
  keptImageIndices: number[]
  stripped: boolean
  excluded: boolean
  forceUnknown: boolean
}

const drafts = ref<EditableDraft[]>(
  props.result.blocks.map(b => ({
    ...b,
    editedText: b.content_text,
    editedType: b.type,
    keptImageIndices: b.image_paths.map((_, i) => i),
    stripped: !!b.stripped_number,
    excluded: false,
    forceUnknown: false,
  }))
)

const splitMode = ref(true)
const forcedOverride = ref(false)
const submitting = ref(false)
const errorMessage = ref<string | null>(null)

const mergedType = ref('essay')
const mergedText = ref('')
const mergedImages = ref<string[]>([])
const mergedKeptIndices = ref<number[]>([])
const mergedFormulas = ref<Record<string, unknown>[]>([])
const mergedTables = ref<Record<string, unknown>[]>([])

const activeDrafts = computed(() => drafts.value.filter(d => !d.excluded))

function shiftPlaceholders(text: string, fOffset: number, tOffset: number): string {
  if (!fOffset && !tOffset) return text
  return text.replace(/⟦([FT])(\d+)⟧/g, (_, kind: string, numStr: string) => {
    const idx = parseInt(numStr, 10)
    return kind === 'F' ? `⟦F${idx + fOffset}⟧` : `⟦T${idx + tOffset}⟧`
  })
}

function shiftTableCells(
  table: Record<string, unknown>,
  fOffset: number,
  tOffset: number,
): Record<string, unknown> {
  if (!Array.isArray(table.cells)) return { ...table }
  const remappedCells = table.cells.map(row =>
    Array.isArray(row)
      ? row.map(cell => (typeof cell === 'string' ? shiftPlaceholders(cell, fOffset, tOffset) : cell))
      : row,
  )
  return { ...table, cells: remappedCells }
}

function syncMergedDraft() {
  const active = activeDrafts.value
  let fOffset = 0
  let tOffset = 0
  const textParts: string[] = []
  const formulasAcc: Record<string, unknown>[] = []
  const tablesAcc: Record<string, unknown>[] = []

  for (const d of active) {
    const draftFormulas = Array.isArray(d.formulas) ? d.formulas : []
    const draftTables = Array.isArray(d.tables) ? d.tables : []
    textParts.push(shiftPlaceholders(d.editedText, fOffset, tOffset))
    for (const f of draftFormulas) formulasAcc.push(f)
    for (const t of draftTables) tablesAcc.push(shiftTableCells(t, fOffset, tOffset))
    fOffset += draftFormulas.length
    tOffset += draftTables.length
  }

  mergedText.value = textParts.join('\n\n')
  mergedFormulas.value = formulasAcc
  mergedTables.value = tablesAcc
  mergedImages.value = active.flatMap(d =>
    d.keptImageIndices.map(i => d.image_paths[i]).filter((p): p is string => Boolean(p))
  )
  mergedKeptIndices.value = mergedImages.value.map((_, i) => i)
  mergedType.value = 'essay'
}

function enterMergeMode() {
  if (!splitMode.value) return
  syncMergedDraft()
  splitMode.value = false
}

function removeMergedImage(idx: number) {
  mergedKeptIndices.value = mergedKeptIndices.value.filter(i => i !== idx)
}

function toggleStripNumber(d: EditableDraft) {
  if (!d.stripped_number) return
  if (d.stripped) {
    if (!d.editedText.trimStart().startsWith(d.stripped_number)) {
      d.editedText = `${d.stripped_number} ${d.editedText}`
    }
    d.stripped = false
  } else {
    if (d.editedText.startsWith(d.stripped_number)) {
      d.editedText = d.editedText.slice(d.stripped_number.length).trimStart()
      d.stripped = true
    } else {
      d.stripped = false
    }
  }
}

function removeImage(d: EditableDraft, idx: number) {
  d.keptImageIndices = d.keptImageIndices.filter(i => i !== idx)
}

function imageUrl(p: string): string {
  return pasteApi.tmpImageUrl(p)
}

async function onConfirm() {
  if (submitting.value) return
  submitting.value = true
  errorMessage.value = null
  try {
    let draftsPayload: PasteDraft[]
    let selected: ConfirmSelectedBlock[]
    if (props.result.multi_detected && !splitMode.value) {
      if (!activeDrafts.value.length) {
        errorMessage.value = '至少保留一道题'
        submitting.value = false
        return
      }
      const finalImages = mergedImages.value.filter((_, i) => mergedKeptIndices.value.includes(i))
      // 构造合成草稿并汇总所有未排除草稿的保留图片、公式与表格元数据（全部位于本次 scratch_tmp/<preview_id>/ 内）
      draftsPayload = [{
        draft_index: 0,
        type: mergedType.value as PasteDraft['type'],
        content_text: mergedText.value,
        image_paths: finalImages,
        stripped_number: null,
        formulas: mergedFormulas.value,
        tables: mergedTables.value,
      }]
      selected = [{
        draft_index: 0,
        type: mergedType.value,
        content_text: mergedText.value,
        keep_image_indices: finalImages.map((_, i) => i),
        force_unknown: false,
      }]
    } else if (forcedOverride.value) {
      const kept = activeDrafts.value
      draftsPayload = kept.map((d, i) => ({
        draft_index: i,
        type: d.editedType as PasteDraft['type'],
        content_text: d.editedText,
        image_paths: d.image_paths,
        stripped_number: null,
      }))
      selected = kept.map((d, i) => ({
        draft_index: i,
        type: d.editedType,
        content_text: d.editedText,
        keep_image_indices: d.keptImageIndices,
        force_unknown: d.forceUnknown,
      }))
    } else {
      draftsPayload = props.result.blocks
      selected = activeDrafts.value.map(d => ({
        draft_index: d.draft_index,
        type: d.editedType,
        content_text: d.editedText,
        keep_image_indices: d.keptImageIndices,
        force_unknown: d.forceUnknown,
      }))
    }
    if (!selected.length) {
      errorMessage.value = '至少保留一道题'
      submitting.value = false
      return
    }
    await pasteApi.confirm(props.result.preview_id, draftsPayload, selected)
    emit('done')
  } catch (e: any) {
    errorMessage.value = e?.message || '保存失败'
  } finally {
    submitting.value = false
  }
}

function onForceUnknown() {
  const initialText = props.rawText || props.result.blocks[0]?.content_text || ''
  drafts.value = [{
    draft_index: 0,
    type: 'unknown',
    content_text: initialText,
    image_paths: [],
    stripped_number: null,
    editedText: initialText,
    editedType: 'unknown',
    keptImageIndices: [],
    stripped: false,
    excluded: false,
    forceUnknown: true,
  }]
  forcedOverride.value = true
}
</script>

<template>
  <div v-if="result.failed && !forcedOverride" class="preview-failed">
    <div class="fail-banner">
      ⚠ 加工失败：{{ result.failure_reason || '未识别到完整题目' }}
    </div>
    <div class="fail-actions">
      <button class="alt" @click="emit('back')">↩ 返回步骤 1 重新粘</button>
      <button class="alt force" @click="onForceUnknown">🪓 强行作为单个题块（不识别字段，整段进题干）</button>
    </div>
    <div class="footer">
      <span class="grow"></span>
      <button class="cancel" @click="emit('back')">✕ 取消</button>
    </div>
  </div>

  <div v-else>
    <div v-if="result.multi_detected" class="multi-banner">
      <div>检测到 {{ result.blocks.length }} 道题，怎么处理？</div>
      <div class="toggle-group">
        <button :class="{ active: splitMode }" @click="splitMode = true">
          ● 拆成 {{ result.blocks.length }} 个题块（推荐）
        </button>
        <button :class="{ active: !splitMode }" @click="enterMergeMode">
          ○ 合并为 1 个题块
        </button>
      </div>
    </div>

    <div class="draft-list">
      <div v-if="result.multi_detected && !splitMode" class="draft-card">
        <div class="card-head">
          <select v-model="mergedType" class="type-select">
            <option value="choice">选择题</option>
            <option value="fill">填空题</option>
            <option value="essay">解答题</option>
            <option value="unknown">未识别</option>
          </select>
        </div>
        <textarea v-model="mergedText" class="text-area" rows="6"></textarea>
        <div v-if="mergedImages.length" class="images">
          <div
            v-for="(p, i) in mergedImages"
            :key="i"
            class="img-thumb"
            :class="{ removed: !mergedKeptIndices.includes(i) }"
          >
            <img :src="imageUrl(p)" alt="img">
            <button v-if="mergedKeptIndices.includes(i)" class="del" @click="removeMergedImage(i)">×</button>
          </div>
        </div>
      </div>

      <template v-else>
        <div v-for="d in activeDrafts" :key="d.draft_index" class="draft-card">
          <div class="card-head">
            <select v-model="d.editedType" class="type-select">
              <option value="choice">选择题</option>
              <option value="fill">填空题</option>
              <option value="essay">解答题</option>
              <option value="unknown">未识别</option>
            </select>
            <span v-if="d.stripped_number" class="stripped-chip">
              {{ d.stripped ? `已剥离题号 "${d.stripped_number}"` : `题号 "${d.stripped_number}" 未剥` }}
              <a @click="toggleStripNumber(d)">{{ d.stripped ? '还原' : '剥离' }}</a>
            </span>
            <span class="grow"></span>
            <a
              v-if="result.multi_detected && splitMode && activeDrafts.length > 1"
              class="exclude"
              @click="d.excluded = true"
            >✕ 不要这个</a>
          </div>
          <textarea v-model="d.editedText" class="text-area" rows="4"></textarea>
          <div v-if="d.image_paths.length" class="images">
            <div
              v-for="(p, i) in d.image_paths"
              :key="i"
              class="img-thumb"
              :class="{ removed: !d.keptImageIndices.includes(i) }"
            >
              <img :src="imageUrl(p)" alt="img">
              <button v-if="d.keptImageIndices.includes(i)" class="del" @click="removeImage(d, i)">×</button>
            </div>
          </div>
        </div>
      </template>
    </div>

    <div class="footer">
      <button class="alt" @click="emit('back')">← 重新粘</button>
      <span class="grow"></span>
      <span class="caption">保存到 ⭐散题集</span>
      <button class="confirm" :disabled="submitting" @click="onConfirm">
        {{ submitting ? '保存中…' : '✓ 加入散题集' }}
      </button>
    </div>
    <div v-if="errorMessage" class="error">⚠ {{ errorMessage }}</div>
  </div>
</template>

<style scoped>
.preview-failed .fail-banner {
  background: var(--color-red-bg); border: 1px solid var(--color-red-border);
  border-radius: var(--radius-base); padding: 14px; color: var(--color-red-fg);
  margin-bottom: 14px; font-size: var(--text-base);
}
.fail-actions { display: flex; flex-direction: column; gap: 8px; }
/* ghost variant: fail 页返回/强行按钮 */
.fail-actions .alt {
  background: var(--color-white); border: 1px solid var(--color-gray-200);
  color: var(--color-gray-600);
  padding: 8px 12px; border-radius: var(--radius-md); cursor: pointer; text-align: left;
  font-size: var(--text-base); font-weight: 500;
  transition: background var(--transition-base);
}
.fail-actions .alt:hover { background: var(--color-gray-50); }
.fail-actions .alt.force { border-style: dashed; }
.multi-banner {
  background: var(--color-amber-bg); border: 1px solid var(--color-amber-border);
  border-radius: var(--radius-base); padding: 10px; margin-bottom: 14px;
  font-size: var(--text-base); color: var(--color-amber-fg);
}
.toggle-group { display: flex; gap: 8px; margin-top: 6px; }
.toggle-group button {
  background: var(--color-white); color: var(--color-gray-600);
  border: 1px solid var(--color-gray-200);
  padding: 4px 12px; border-radius: var(--radius-sm); cursor: pointer;
  font-size: var(--text-base); font-weight: 500;
  transition: background var(--transition-base);
}
.toggle-group button:hover { background: var(--color-gray-50); }
.toggle-group button.active {
  background: var(--color-primary-500); color: var(--color-white);
  border-color: var(--color-primary-500);
}
.draft-list { max-height: 50vh; overflow: auto; padding-right: 4px; }
.draft-card {
  border: 1px solid var(--color-gray-200); border-radius: var(--radius-base);
  padding: 10px; margin-bottom: 8px; background: var(--color-primary-50);
}
.card-head {
  display: flex; align-items: center; gap: 8px; margin-bottom: 6px;
  font-size: var(--text-base);
}
.type-select {
  border: 1px solid var(--color-gray-200); border-radius: var(--radius-sm);
  padding: 2px 6px; font-size: var(--text-base); outline: none;
}
.type-select:focus { border-color: var(--color-primary-500); }
/* amber chip: 题号剥离状态 */
.stripped-chip {
  background: var(--color-amber-bg); color: var(--color-amber-fg);
  padding: 1px 7px; border-radius: 8px; font-size: var(--text-sm);
  border: 1px solid var(--color-amber-border);
}
.stripped-chip a {
  margin-left: 4px; text-decoration: underline; cursor: pointer;
  color: var(--color-primary-700);
}
/* danger text: 排除按钮 */
.exclude { color: #b91c1c; cursor: pointer; font-size: var(--text-sm); }
.text-area {
  width: 100%; box-sizing: border-box;
  border: 1px solid var(--color-gray-200); border-radius: var(--radius-sm);
  padding: 6px; resize: vertical;
  font-family: inherit; font-size: var(--text-md); line-height: 1.5;
  background: var(--color-white); outline: none;
}
.text-area:focus { border-color: var(--color-primary-500); }
.images { display: flex; gap: 6px; margin-top: 6px; }
.img-thumb { position: relative; }
.img-thumb img { width: 60px; height: 50px; object-fit: cover; border-radius: var(--radius-sm); }
.img-thumb.removed { display: none; }
/* danger variant: 删除图片按钮 */
.del {
  position: absolute; top: -6px; right: -6px;
  background: var(--color-white); color: #b91c1c;
  border: 1px solid var(--color-red-border);
  width: 18px; height: 18px;
  border-radius: 50%; cursor: pointer; font-size: var(--text-base);
  line-height: 1; display: flex; align-items: center; justify-content: center;
  transition: background var(--transition-base);
}
.del:hover { background: var(--color-red-bg); }
.footer {
  display: flex; align-items: center;
  margin-top: 14px; padding-top: 12px;
  border-top: 1px solid var(--color-gray-200);
}
/* ghost variant: ← 重新粘 按钮 */
.alt {
  background: var(--color-white); border: 1px solid var(--color-gray-200);
  color: var(--color-gray-600);
  padding: 5px 12px; border-radius: var(--radius-md); cursor: pointer;
  font-size: var(--text-base); font-weight: 500;
  transition: background var(--transition-base);
}
.alt:hover { background: var(--color-gray-50); }
/* primary variant: 确认入库按钮 */
.confirm {
  background: var(--color-primary-500); color: var(--color-white);
  border: 1px solid var(--color-primary-500);
  padding: 5px 16px; border-radius: var(--radius-md); cursor: pointer;
  font-size: var(--text-base); font-weight: 500;
  transition: background var(--transition-base), box-shadow var(--transition-base);
}
.confirm:hover { background: var(--color-primary-600); border-color: var(--color-primary-600); box-shadow: var(--shadow-sm); }
.confirm:disabled { opacity: 0.5; cursor: not-allowed; }
.caption { color: var(--color-gray-400); font-size: var(--text-sm); margin-right: 10px; }
/* ghost variant: ✕ 取消按钮 */
.cancel {
  background: var(--color-white); color: var(--color-gray-600);
  border: 1px solid var(--color-gray-200);
  padding: 5px 14px; border-radius: var(--radius-md); cursor: pointer;
  font-size: var(--text-base); font-weight: 500;
  transition: background var(--transition-base);
}
.cancel:hover { background: var(--color-gray-50); }
.error { margin-top: 10px; color: var(--color-red-fg); font-size: var(--text-base); }
.grow { flex: 1; }
</style>
