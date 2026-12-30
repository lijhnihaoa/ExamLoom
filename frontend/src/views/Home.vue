<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted } from 'vue'
import TopBar from '../components/TopBar.vue'
import PaperList from '../components/PaperList.vue'
import BlockGrid from '../components/BlockGrid.vue'
import CanvasArea from '../components/CanvasArea.vue'
import { fireEsc } from '../utils/escBus'

const leftCollapsed = ref(localStorage.getItem('leftRailCollapsed') === '1')
watch(leftCollapsed, v => localStorage.setItem('leftRailCollapsed', v ? '1' : '0'))

const rightWidth = ref(
  parseInt(localStorage.getItem('canvasWidth') || '480')
)
watch(rightWidth, v => localStorage.setItem('canvasWidth', String(v)))

let startX = 0
let startWidth = 0

function onResizerDown(e: MouseEvent) {
  startX = e.clientX
  startWidth = rightWidth.value
  document.body.style.cursor = 'col-resize'
  document.body.style.userSelect = 'none'
  window.addEventListener('mousemove', onResizerMove)
  window.addEventListener('mouseup', onResizerUp)
  e.preventDefault()
}

function onResizerMove(e: MouseEvent) {
  const delta = startX - e.clientX
  rightWidth.value = Math.max(320, Math.min(960, startWidth + delta))
}

function onResizerUp() {
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
  window.removeEventListener('mousemove', onResizerMove)
  window.removeEventListener('mouseup', onResizerUp)
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    if (fireEsc()) e.preventDefault()
  } else if (
    e.key === '/' &&
    !(e.target as HTMLElement)?.closest('input, textarea, [contenteditable="true"], [contenteditable=""]')
  ) {
    e.preventDefault()
    const sel = leftCollapsed.value
      ? '.search-input'              // BlockGrid 搜索框
      : '.pl-search input'           // PaperList 搜索框
    document.querySelector<HTMLInputElement>(sel)?.focus()
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onUnmounted(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div class="app">
    <TopBar />
    <div class="main">
      <aside class="left" :class="{ collapsed: leftCollapsed }"
             :title="leftCollapsed ? '展开试卷栏' : undefined"
             @click="leftCollapsed && (leftCollapsed = false)">
        <button v-if="leftCollapsed" class="rail-expand" title="展开试卷栏">
          <svg width="12" height="12" viewBox="0 0 12 12">
            <path d="M4 2 L8 6 L4 10" stroke="currentColor" stroke-width="1.6" fill="none"
                  stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </button>
        <template v-else>
          <button class="rail-collapse" @click.stop="leftCollapsed = true" title="折叠试卷栏">
            <svg width="12" height="12" viewBox="0 0 12 12">
              <path d="M8 2 L4 6 L8 10" stroke="currentColor" stroke-width="1.6" fill="none"
                    stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
          </button>
          <PaperList />
        </template>
      </aside>
      <section class="mid"><BlockGrid /></section>
      <div class="resizer" @mousedown="onResizerDown" title="左右拖动调整画布宽度"></div>
      <section class="right" :style="{ width: rightWidth + 'px' }"><CanvasArea /></section>
    </div>
  </div>
</template>

<style scoped>
.app { display: flex; flex-direction: column; height: 100vh; min-width: 1024px; }
.main { flex: 1; display: flex; min-height: 0; }

.left {
  width: 220px;
  border-right: 1px solid var(--color-gray-200);
  background: var(--color-white);
  flex-shrink: 0;
  display: flex; flex-direction: column;
  position: relative;
}
.left.collapsed {
  width: 36px;
  padding: 0;
  overflow: hidden;
  cursor: pointer;
  transition: background var(--transition-base);
}
.left.collapsed:hover { background: var(--color-gray-50); }
.rail-expand, .rail-collapse {
  background: transparent; border: 0;
  color: var(--color-gray-500);
  width: 24px; height: 24px;
  display: inline-flex; align-items: center; justify-content: center;
  border-radius: var(--radius-sm);
}
.rail-expand { width: 100%; height: 36px; }
/* 与左栏头部 ☑ 对称:常驻浅灰底,做成独立图标按钮,避免与 ☑ 误点 */
.rail-collapse { position: absolute; top: 6px; right: 6px; z-index: 1; background: var(--color-gray-100); }
.rail-collapse:hover { background: var(--color-gray-200); color: var(--color-gray-900); }

.mid { flex: 1; overflow: auto; min-width: 0; background: var(--color-gray-25); }
.right {
  flex-shrink: 0;
  background: var(--color-gray-25);
  overflow: auto;
}
.resizer {
  width: 5px;
  cursor: col-resize;
  background: var(--color-gray-200);
  transition: background var(--transition-base);
  flex-shrink: 0;
}
.resizer:hover, .resizer:active { background: var(--color-primary-500); }
</style>
