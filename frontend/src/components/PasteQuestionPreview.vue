<script setup lang="ts">
import { ref, computed } from 'vue'
import { pasteApi, type PreviewResult, type PasteDraft, type ConfirmSelectedBlock } from '../api/paste'

const props = defineProps<{ result: PreviewResult }>()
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
const submitting = ref(false)
const errorMessage = ref<string | null>(null)

const visibleDrafts = computed(() => {
  if (props.result.multi_detected && !splitMode.value) {
    return [{
      ...drafts.value[0],
      editedText: drafts.value.map(d => d.editedText).join('\n\n'),
      editedType: 'essay',
      keptImageIndices: drafts.value.flatMap(d => d.keptImageIndices),
    }]
  }
  return drafts.value.filter(d => !d.excluded)
})

function toggleStripNumber(d: EditableDraft) {
  if (!d.stripped_number) return
  if (d.stripped) {
    d.editedText = `${d.stripped_number} ${d.editedText}`
    d.stripped = false
  } else {
    if (d.editedText.startsWith(d.stripped_number)) {
      d.editedText = d.editedText.slice(d.stripped_number.length).trimStart()
    }
    d.stripped = true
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
    let selected: ConfirmSelectedBlock[]
    if (props.result.multi_detected && !splitMode.value) {
      const all = drafts.value
      selected = [{
        draft_index: 0,
        type: 'essay',
        content_text: all.map(d => d.editedText).join('\n\n'),
        keep_image_indices: all[0].keptImageIndices,
        force_unknown: false,
      }]
    } else {
      selected = drafts.value
        .filter(d => !d.excluded)
        .map(d => ({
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
    await pasteApi.confirm(props.result.preview_id, props.result.blocks, selected)
    emit('done')
  } catch (e: any) {
    errorMessage.value = e?.message || '保存失败'
  } finally {
    submitting.value = false
  }
}

function onForceUnknown() {
  drafts.value = [{
    draft_index: 0,
    type: 'unknown',
    content_text: '',
    image_paths: [],
    stripped_number: null,
    editedText: '',
    editedType: 'unknown',
    keptImageIndices: [],
    stripped: false,
    excluded: false,
    forceUnknown: true,
  }]
}
</script>

<template>
  <div v-if="result.failed" class="preview-failed">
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
        <button :class="{ active: !splitMode }" @click="splitMode = false">
          ○ 合并为 1 个题块
        </button>
      </div>
    </div>

    <div class="draft-list">
      <div v-for="d in visibleDrafts" :key="d.draft_index" class="draft-card">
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
            v-if="result.multi_detected && splitMode && visibleDrafts.length > 1"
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
