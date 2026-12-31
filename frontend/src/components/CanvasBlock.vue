<script setup lang="ts">
import type { ProjectBlockRow, AnswerGroup } from '../api/projects'
import { computed } from 'vue'
import { useProjects } from '../stores/projects'
import { papersApi } from '../api/papers'
import FormulaImg from './FormulaImg.vue'
import { isBigQuestion } from '../utils/bigQuestion'

const props = defineProps<{
  row: ProjectBlockRow
  displayNumber: number
  answerItem?: { content_text: string } | null
  answerGroup?: AnswerGroup | null
}>()
const projects = useProjects()

const studentBlankPx = computed(() => {
  if (!projects.hideAnswers) return 0
  if (!isBigQuestion(props.row, projects.answerGroups, props.row.block.content_text)) return 0
  const lines = projects.current?.student_answer_lines ?? 8
  return lines * 8  // 每行 8mm; CSS 用 mm 单位
})

const imageUrl = (id: string) => papersApi.imageUrl(id)

function blockNumLabel(row: typeof props.row): string | number {
  if (row.block.original_number != null) return row.block.original_number
  const nums = (row.block.answer_items ?? []).map(i => i.num).filter(n => n != null)
  if (nums.length === 0) return '—'
  const mn = Math.min(...nums), mx = Math.max(...nums)
  return mn === mx ? mn : `${mn}-${mx}`
}

// 来源标签:逗号分段 [年份,地区,学段,轮次,题号];识别不到时后端已回退 [试卷名],
// 故拼成「试卷名,题号」。存量数据无 paper_source_parts 时回退旧的 paper_label。
const sourceLabel = computed(() => {
  const b = props.row.block
  const num = blockNumLabel(props.row)
  const parts = b.paper_source_parts
  if (parts && parts.length) return [...parts, num].join(',')
  return `${b.paper_label || '?'},${num}`
})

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

function cellSpan(tableIdx: number, rowIdx: number, cellIdx: number): number {
  return props.row.block.tables_meta?.[tableIdx - 1]?.cell_spans?.[rowIdx]?.[cellIdx] ?? 1
}

function cellRowSpan(tableIdx: number, rowIdx: number, cellIdx: number): number {
  return props.row.block.tables_meta?.[tableIdx - 1]?.cell_rowspans?.[rowIdx]?.[cellIdx] ?? 1
}

function imageStyle(idx: number) {
  const pct = props.row.block.image_meta?.[idx]?.display_width_pct
  return pct ? { maxWidth: `${pct}%` } : undefined
}
</script>

<template>
  <div class="cb" :class="props.row.slot">
    <span class="drag-handle">⋮⋮</span>
    <button class="x-del" @click="projects.removeBlock(props.row.id)" aria-label="删除">×</button>

    <div class="cb-hdr">
      <span class="cb-num">{{ props.row.slot === 'answer' ? '答' : '题' }}{{ props.displayNumber }}</span>
      <span v-if="props.row.block.paper_id !== 'scratchpad'" class="cb-src">
        {{ sourceLabel }}
      </span>
    </div>

    <img v-if="props.row.block.type === 'image'" :src="imageUrl(props.row.block.id)" class="img-body" alt="图像" />
    <template v-else>
      <pre class="cb-body"><template
        v-for="(part, i) in splitContent(props.row.block.content_text || '')"
        :key="i"
      ><FormulaImg
        v-if="part.kind === 'formula'"
        :block-id="props.row.block.id"
        :idx="part.idx"
        :mathml="props.row.block.formulas_meta?.[part.idx - 1]?.mathml"
        :kind="props.row.block.formulas_meta?.[part.idx - 1]?.kind"
        :height-em="props.row.block.formulas_meta?.[part.idx - 1]?.height_em"
      /><table
        v-else-if="part.kind === 'table'"
        class="inline-tbl"
      ><tr
        v-for="(row, ri) in props.row.block.tables_meta?.[part.idx - 1]?.cells || []"
        :key="ri"
      ><template
        v-for="(cell, ci) in row"
        :key="ci"
      ><td
        v-if="cellRowSpan(part.idx, ri, ci) !== 0"
        :colspan="cellSpan(part.idx, ri, ci)"
        :rowspan="cellRowSpan(part.idx, ri, ci) > 1 ? cellRowSpan(part.idx, ri, ci) : undefined"
      ><template
        v-for="(cellPart, cpi) in splitContent(cell)"
        :key="cpi"
      ><FormulaImg
        v-if="cellPart.kind === 'formula'"
        :block-id="props.row.block.id"
        :idx="cellPart.idx"
        :mathml="props.row.block.formulas_meta?.[cellPart.idx - 1]?.mathml"
        :kind="props.row.block.formulas_meta?.[cellPart.idx - 1]?.kind"
        :height-em="props.row.block.formulas_meta?.[cellPart.idx - 1]?.height_em"
      /><template v-else-if="cellPart.kind === 'text'">{{ cellPart.value }}</template><template v-else>{{ cell }}</template></template></td></template></tr></table><template v-else>{{ part.value }}</template></template></pre>

      <div v-if="props.answerItem" class="cb-ans">
        <b>答案：</b><template
          v-for="(part, i) in splitContent(props.answerItem.content_text || '')"
          :key="i"
        ><FormulaImg
          v-if="part.kind === 'formula' && props.answerGroup"
          :block-id="props.answerGroup.block_id"
          :idx="part.idx"
          :mathml="props.answerGroup.formulas_meta?.[part.idx - 1]?.mathml"
          :kind="props.answerGroup.formulas_meta?.[part.idx - 1]?.kind"
          :height-em="props.answerGroup.formulas_meta?.[part.idx - 1]?.height_em"
        /><template v-else-if="part.kind === 'text'">{{ part.value }}</template></template>
      </div>

      <div v-if="props.row.block.image_path" class="inline-imgs">
        <img
          v-for="(_, i) in props.row.block.image_path.split(';').filter(Boolean)"
          :key="i"
          :src="papersApi.imageUrlAt(props.row.block.id, i + 1)"
          class="inline-img"
          :style="imageStyle(i)"
          alt="题目插图"
        />
      </div>
    </template>

    <div v-if="studentBlankPx > 0" class="student-blank" :style="{ height: studentBlankPx + 'mm' }"></div>
  </div>
</template>

<style scoped>
.cb {
  background: var(--color-white);
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-md);
  padding: 10px 12px;
  margin-bottom: 6px;
  position: relative;
  cursor: grab;
  transition: var(--transition-base);
}
.cb:hover { border-color: var(--color-primary-200); }

/* 答案块视觉黏合 */
.cb.answer {
  margin-top: -3px;
  border-top: 1px dashed var(--color-gray-200);
  border-top-left-radius: 0; border-top-right-radius: 0;
  background: var(--color-gray-25);
}
.cb.answer .cb-num { background: var(--color-gray-100); color: var(--color-gray-600); }
.cb.answer .cb-hdr::before {
  content: '↵'; color: var(--color-gray-400); font-size: 14px; margin-right: -4px;
}

.drag-handle {
  position: absolute; top: 12px; left: -4px;
  width: 14px; height: 26px;
  color: var(--color-gray-300); font-size: 9px; line-height: 1;
  display: flex; align-items: center; justify-content: center;
  cursor: grab; opacity: 0; transition: opacity var(--transition-base);
}
.cb:hover .drag-handle { opacity: 1; left: 2px; }

.x-del {
  position: absolute; top: 8px; right: 8px;
  width: 22px; height: 22px; border-radius: var(--radius-base);
  display: none; align-items: center; justify-content: center;
  color: var(--color-gray-400); background: transparent; border: 0;
  font-size: 14px;
}
.cb:hover .x-del { display: flex; }
.x-del:hover { background: var(--color-red-bg); color: var(--color-red-fg); }

.cb-hdr { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; font-size: var(--text-base); }
.cb-num {
  background: var(--color-primary-50); color: var(--color-primary-700);
  font-weight: 600; font-size: var(--text-base);
  padding: 2px 7px; border-radius: var(--radius-sm);
  font-variant-numeric: tabular-nums;
}
.cb-src { color: var(--color-gray-400); font-size: var(--text-sm); }

.cb-body {
  font-size: var(--text-md); color: var(--color-gray-900); line-height: 1.6;
  white-space: pre-wrap; word-break: break-word; margin: 0; font-family: inherit;
}

.cb-ans {
  margin-top: 8px; padding: 6px 10px;
  background: var(--color-amber-bg);
  border-left: 2px solid var(--color-amber-fg);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  font-size: var(--text-base); color: var(--color-gray-600); line-height: 1.55;
}
.cb-ans b { color: var(--color-amber-fg); margin-right: 4px; }

.img-body { max-width: 100%; object-fit: contain; display: block; }
.inline-imgs { margin-top: 8px; }
.inline-img { max-width: 40%; height: auto; display: block; margin: 4px 0; }
.inline-tbl { border-collapse: collapse; margin: 6px 0; font-size: 0.95em; }
.inline-tbl td { border: 1px solid var(--color-gray-300); padding: 2px 6px; text-align: center; }

.student-blank {
  margin-top: 8px;
  border: 1px dashed var(--color-gray-200);
  border-radius: var(--radius-sm);
  width: 100%;
}
</style>
