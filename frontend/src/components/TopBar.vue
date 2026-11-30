<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import UploadDialog from './UploadDialog.vue'
import ExportDialog from './ExportDialog.vue'
import ProjectSwitcher from './ProjectSwitcher.vue'
import { useProjects } from '../stores/projects'
import { useUI } from '../stores/ui'

const open = ref(false)
const exportOpen = ref(false)
const projects = useProjects()
const ui = useUI()
const router = useRouter()
</script>

<template>
  <header class="top">
    <div class="logo" title="Paper Splitter" aria-label="Paper Splitter"></div>
    <!-- 上传试卷:贴近左侧「试卷栏」(PaperList);组卷下拉+导出:贴近右侧「组卷区」(CanvasArea)。
         顶栏左右镜像内容区,每个操作落在它内容区的同侧。 -->
    <button class="btn ghost" :disabled="ui.anyListSelecting" @click="open = true">＋ 上传试卷</button>
    <span class="grow"></span>
    <ProjectSwitcher />
    <button class="btn primary"
            :disabled="!projects.currentId || ui.anyListSelecting"
            @click="exportOpen = true">⬇ 导出</button>
    <!-- 记录中心:全局中性入口(默认试卷页签);下拉/侧栏的 🗄 仍按上下文预选对应页签。 -->
    <button class="btn ghost btn-archive" :disabled="ui.anyListSelecting"
            @click="router.push('/archive')" title="查看已归档试卷 / 组卷">🗄 记录中心</button>
    <!-- 使用说明:全局中性入口,跳转静态说明页。 -->
    <button class="btn ghost btn-help" :disabled="ui.anyListSelecting"
            @click="router.push('/help')" title="查看使用说明">❓ 使用说明</button>
    <UploadDialog v-if="open" @close="open = false" />
    <ExportDialog v-if="exportOpen" @close="exportOpen = false" />
  </header>
</template>

<style scoped>
.top {
  height: 48px;
  background: var(--color-white);
  border-bottom: 1px solid var(--color-gray-200);
  padding: 0 16px;
  display: flex; align-items: center; gap: 10px;
}
.logo {
  width: 24px; height: 24px;
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, var(--color-primary-500), var(--color-primary-400));
  box-shadow: 0 1px 2px rgba(99,102,241,0.25);
  flex-shrink: 0;
}
.grow { flex: 1; }
.btn {
  padding: 5px 12px;
  border-radius: var(--radius-md);
  font-size: var(--text-base);
  font-weight: 500;
  transition: var(--transition-base);
}
.btn.ghost { background: var(--color-white); color: var(--color-gray-600); border: 1px solid var(--color-gray-200); }
.btn.ghost:hover:not(:disabled) { background: var(--color-gray-50); }
.btn.primary { background: var(--color-primary-500); color: var(--color-white); border: 1px solid var(--color-primary-500); }
.btn.primary:hover:not(:disabled) { background: var(--color-primary-600); }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
