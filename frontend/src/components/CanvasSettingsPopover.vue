<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useProjects } from '../stores/projects'
import { onEsc, offEsc } from '../utils/escBus'

const projects = useProjects()
const emit = defineEmits<{ close: [] }>()

function toggleDrag() {
  if (!projects.current) return
  projects.patch({ drag_with_answer: projects.current.drag_with_answer ? 0 : 1 })
}

function handleOutside(e: MouseEvent) {
  if (!(e.target as HTMLElement).closest('.canvas-settings-pop, .gear-btn')) emit('close')
}

onMounted(() => {
  setTimeout(() => document.addEventListener('mousedown', handleOutside), 0)
  onEsc('canvas-settings', () => emit('close'))
})
onUnmounted(() => {
  document.removeEventListener('mousedown', handleOutside)
  offEsc('canvas-settings')
})
</script>

<template>
  <div class="canvas-settings-pop">
    <div class="ttl">画布行为</div>
    <label class="row">
      <input type="checkbox"
             :checked="!!projects.current?.drag_with_answer"
             @change="toggleDrag" />
      <span>从题块网格拖入时自动带上答案</span>
    </label>
  </div>
</template>

<style scoped>
.canvas-settings-pop {
  position: absolute; top: calc(100% + 6px); right: 0; width: 280px;
  background: var(--color-white);
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  padding: 10px 12px; z-index: 50;
  font-size: var(--text-base);
}
.ttl { font-weight: 600; color: var(--color-gray-900); margin-bottom: 6px; }
.row { display: flex; align-items: center; gap: 6px; padding: 4px 0; cursor: pointer; }
</style>
