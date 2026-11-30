<script setup lang="ts">
defineProps<{
  lines?: number    // 主文行数，默认 1
  tag?: boolean     // 是否带一行 tag 占位，默认 false
  count?: number    // 重复 N 个骨架卡，默认 1
}>()
</script>

<template>
  <div class="skel-wrap">
    <div v-for="i in (count ?? 1)" :key="i" class="skel">
      <div v-for="j in (lines ?? 1)" :key="j" class="line"
           :style="{ width: j === (lines ?? 1) ? '60%' : '100%' }"></div>
      <div v-if="tag" class="line tag"></div>
    </div>
  </div>
</template>

<style scoped>
.skel {
  background: var(--color-white);
  border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-md);
  padding: 8px 10px;
  margin-bottom: 4px;
}
.line {
  background: linear-gradient(90deg, var(--color-gray-100), var(--color-gray-200), var(--color-gray-100));
  background-size: 200% 100%;
  border-radius: 2px;
  height: 10px;
  margin-bottom: 6px;
  animation: shimmer 1.4s linear infinite;
}
.line.tag { width: 60px !important; height: 14px; margin-bottom: 0; }
</style>
