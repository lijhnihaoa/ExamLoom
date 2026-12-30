<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import { VueDraggableNext } from 'vue-draggable-next'
import CanvasHeader from './CanvasHeader.vue'
import CanvasBlock from './CanvasBlock.vue'
import EmptyState from './EmptyState.vue'
import InlineError from './InlineError.vue'
import { useProjects } from '../stores/projects'
import type { ProjectBlockRow, AnswerItem, AnswerGroup } from '../api/projects'
import { computeDisplayNumbers } from '../utils/displayNumbers'
import { restitchPairs } from '../utils/restitchPairs'

const projects = useProjects()

const localList = ref<ProjectBlockRow[]>([...projects.canvasRows])
const errorMsg = ref<string | null>(null)

watch(() => projects.canvasRows, (rows) => { localList.value = [...rows] }, { deep: true })

// 答案行的题号沿用其配对 question 的展示号 —— 避免"题5 ↔ 答2"错位。
// 老数据 paired_block_id 为空时回退独立计数,保证 UI 不空。
// 同一题块加 2 次的场景由 utils/displayNumbers 处理:question 按位置赋号,
// answer 按出现顺序匹配同 paired_block_id 的下一个 question。
const displayNumbers = computed<number[]>(() => computeDisplayNumbers(localList.value))

function lookupAnswer(row: ProjectBlockRow): { item: AnswerItem; group: AnswerGroup } | null {
  if (row.slot !== 'question') return null
  const num = row.block.original_number
  if (num == null) return null
  const pairedId = row.block.paired_block_id
  for (const g of projects.answerGroups) {
    if (g.paper_id !== row.block.paper_id) continue
    // 已配对独立解答块的大题不得匹配其他题型的答案组，仅允许命中其自身配对块
    if (pairedId && g.block_id !== pairedId) continue
    const it = g.answer_items.find(i => i.num === num)
    if (it) return { item: it, group: g }
  }
  return null
}

function rowAnswerForDisplay(row: ProjectBlockRow): { item: AnswerItem; group: AnswerGroup } | null {
  if (projects.hideAnswers) return null
  return lookupAnswer(row)
}

async function onUpdate() {
  // Sortable 的 DOM 操作和 v-model 同步在同一 tick 里;
  // 等下一 tick 再改 localList,否则 Vue diff 与 Sortable 的 DOM 状态错位,
  // 视觉上表现为"再点一下才生效"。
  await nextTick()
  const stitched = restitchPairs(localList.value)
  const changed = stitched.some((r, i) => r.id !== localList.value[i].id)
  if (changed) localList.value = stitched
  try {
    await projects.reorder(localList.value.map(r => r.id))
  } catch (e: any) {
    localList.value = [...projects.canvasRows]
    errorMsg.value = `重排失败，已恢复原顺序：${e?.message || e}`
  }
}

// 从 BlockGrid 异组拖入。clone 已生成的占位 row 现在在 localList[idx],
// 它的 id 以 __pending__ 开头。把它换成后端返回的真实 ProjectBlockRow。
async function onAdd(evt: { newIndex: number }) {
  const idx = evt.newIndex
  const placeholder = localList.value[idx] as { id: string; block_id: string } | undefined
  if (!placeholder || !placeholder.id.startsWith('__pending__')) return
  // 删占位再调 store 插入到同一位置
  localList.value.splice(idx, 1)
  const withAnswer = !!projects.current?.drag_with_answer
  try {
    await projects.addBlockAt(placeholder.block_id, withAnswer, idx)
  } catch (e: any) {
    localList.value = [...projects.canvasRows]
    errorMsg.value = `添加题块失败：${e?.message || e}`
  }
}
</script>

<template>
  <div class="canvas">
    <InlineError v-if="errorMsg" :message="errorMsg" @dismiss="errorMsg = null" />
    <CanvasHeader v-if="projects.currentId" />
    <VueDraggableNext
      v-if="projects.currentId"
      v-model:list="localList"
      :animation="150"
      :group="{ name: 'blocks', pull: true, put: true }"
      :disabled="projects.hideAnswers"
      :force-auto-scroll-fallback="true"
      class="zone"
      :class="{ empty: !localList.length }"
      @update="onUpdate"
      @add="onAdd"
    >
      <CanvasBlock
        v-for="(row, idx) in localList"
        v-show="!projects.hideAnswers || row.slot !== 'answer'"
        :key="row.id"
        :row="row"
        :display-number="displayNumbers[idx]"
        :answer-item="rowAnswerForDisplay(row)?.item ?? null"
        :answer-group="rowAnswerForDisplay(row)?.group ?? null"
      />
    </VueDraggableNext>
    <EmptyState
      v-else
      icon="📁" message="未选择组卷"
      sub="在顶栏的组卷下拉里选一个或新建"
    />
  </div>
</template>

<style scoped>
.canvas {
  display: flex; flex-direction: column;
  height: 100%;
  padding: 14px;
  box-sizing: border-box;
  gap: 8px;
}
.zone {
  flex: 1; overflow: auto; min-height: 120px; width: 100%;
}
.zone.empty {
  border: 2px dashed var(--color-primary-200);
  border-radius: var(--radius-lg);
  background: rgba(99, 102, 241, 0.03);
  display: flex; align-items: center; justify-content: center;
  color: var(--color-primary-700);
  font-size: var(--text-md);
  font-weight: 500;
}
.zone.empty::before {
  content: '＋ 从左侧拖题块进来';
}
</style>
