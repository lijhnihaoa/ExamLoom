<script setup lang="ts">
defineProps<{
  icon: string
  message: string
  sub?: string
  variant?: 'default' | 'danger' | 'dashed-primary'
}>()
</script>

<template>
  <div class="empty" :class="variant ?? 'default'">
    <div class="ico">{{ icon }}</div>
    <div class="msg">{{ message }}</div>
    <div v-if="sub" class="sub">{{ sub }}</div>
  </div>
</template>

<style scoped>
.empty {
  padding: 60px 24px;
  text-align: center;
  color: var(--color-gray-400);
}
.empty.dashed-primary {
  border: 2px dashed var(--color-primary-200);
  background: rgba(99,102,241,0.03);
  border-radius: var(--radius-lg);
  color: var(--color-primary-700);
}
.empty.danger .msg { color: #b91c1c; }
.ico { font-size: 32px; opacity: 0.5; margin-bottom: 10px; }
.empty.dashed-primary .ico { opacity: 0.8; }
.msg { font-size: var(--text-md); font-weight: 500; }
.sub { font-size: var(--text-sm); margin-top: 6px; color: var(--color-gray-400); }
</style>
