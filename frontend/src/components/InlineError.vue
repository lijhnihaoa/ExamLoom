<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'

const props = defineProps<{
  message: string
  onRetry?: () => void
  duration?: number   // 自动消失毫秒数，默认 5000；0 表示永不消失
}>()

const emit = defineEmits<{ dismiss: [] }>()

let timer: ReturnType<typeof setTimeout> | null = null

onMounted(() => {
  const dur = props.duration ?? 5000
  if (dur > 0) {
    timer = setTimeout(() => emit('dismiss'), dur)
  }
})

onUnmounted(() => {
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <div class="err-bar">
    <span class="icon">⚠</span>
    <span class="msg">{{ message }}</span>
    <button v-if="onRetry" class="retry" @click="onRetry">重试</button>
    <button class="x" @click="emit('dismiss')" aria-label="关闭">×</button>
  </div>
</template>

<style scoped>
.err-bar {
  display: flex; align-items: center; gap: 8px;
  padding: 6px 10px;
  background: var(--color-red-bg);
  border: 1px solid var(--color-red-border);
  border-radius: var(--radius-base);
  color: var(--color-red-fg);
  font-size: var(--text-base);
}
.icon { font-size: 13px; flex-shrink: 0; }
.msg { flex: 1; min-width: 0; }
.retry {
  padding: 2px 8px;
  background: var(--color-white);
  border: 1px solid var(--color-red-border);
  border-radius: var(--radius-sm);
  color: #b91c1c;
  font-weight: 500;
}
.x { background: transparent; border: 0; color: var(--color-red-fg); padding: 0 4px; font-size: 16px; line-height: 1; }
</style>
