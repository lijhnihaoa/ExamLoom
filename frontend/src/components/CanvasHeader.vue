<script setup lang="ts">
import { ref } from 'vue'
import { useProjects } from '../stores/projects'
import CanvasSettingsPopover from './CanvasSettingsPopover.vue'

const projects = useProjects()
const gearOpen = ref(false)

function setStudent(student: boolean) {
  projects.setHideAnswers(student)
}

function onLinesChange(e: Event) {
  if (!projects.current) return
  const v = Number((e.target as HTMLInputElement).value)
  if (Number.isFinite(v) && v >= 1 && v <= 30) {
    projects.patch({ student_answer_lines: v })
  }
}
</script>

<template>
  <div v-if="projects.current" class="ch">
    <div class="meta">
      <div class="name">{{ projects.current.name }}</div>
      <div class="sub">{{ projects.canvasRows.length }} 块</div>
    </div>

    <div class="seg">
      <button :class="{ on: !projects.hideAnswers }" @click="setStudent(false)">教师版</button>
      <button :class="{ on: projects.hideAnswers }" @click="setStudent(true)">学生版</button>
    </div>

    <label v-if="projects.hideAnswers" class="lines">
      留空
      <input type="number" min="1" max="30"
             :value="projects.current.student_answer_lines"
             @change="onLinesChange" />
      行
    </label>

    <div class="gear-wrap">
      <button class="gear-btn" :class="{ on: gearOpen }" @click="gearOpen = !gearOpen" title="更多设置">⚙</button>
      <CanvasSettingsPopover v-if="gearOpen" @close="gearOpen = false" />
    </div>
  </div>
  <div v-else class="empty">先在顶栏选择或新建一个组卷</div>
</template>

<style scoped>
.ch {
  padding: 10px 14px;
  display: flex; align-items: center; gap: 12px;
  border-bottom: 1px solid var(--color-gray-100);
  background: var(--color-white);
}
.meta { flex: 1; min-width: 0; }
.name { font-size: var(--text-lg); font-weight: 600; color: var(--color-gray-900); }
.sub { font-size: var(--text-sm); color: var(--color-gray-500); margin-top: 2px; }

.seg {
  display: inline-flex; padding: 2px;
  background: var(--color-gray-100);
  border-radius: var(--radius-md);
  font-size: var(--text-base);
}
.seg button {
  padding: 4px 10px; border: 0; background: transparent;
  border-radius: var(--radius-base);
  color: var(--color-gray-600); font-weight: 500;
}
.seg button.on {
  background: var(--color-white);
  color: var(--color-gray-900);
  box-shadow: var(--shadow-sm);
}

.lines { display: inline-flex; align-items: center; gap: 4px; font-size: var(--text-base); color: var(--color-gray-600); }
.lines input {
  width: 42px; padding: 3px 5px;
  border: 1px solid var(--color-gray-200); border-radius: var(--radius-base);
  font-size: var(--text-base); outline: none; text-align: center;
}

.gear-wrap { position: relative; }
.gear-btn {
  width: 28px; height: 28px;
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-md);
  background: var(--color-white);
  color: var(--color-gray-500);
  font-size: 13px;
}
.gear-btn:hover, .gear-btn.on { background: var(--color-gray-50); color: var(--color-gray-900); }

.empty { padding: 30px 0; text-align: center; color: var(--color-gray-400); font-size: var(--text-md); }
</style>
