<script setup lang="ts">
interface Group { key: string; label: string; items: any[] }
defineProps<{
  groups: Group[]
  loading: boolean
  selectMode: boolean
  selectedIds: Set<string>
  labelOf: (item: any) => string
  showExport: boolean
}>()
defineEmits<{
  (e: 'restore', id: string): void
  (e: 'export', item: any): void
  (e: 'export-docx', item: any): void
  (e: 'toggle', id: string): void
}>()
</script>

<template>
  <div class="al">
    <div v-if="loading" class="al-empty">加载中…</div>
    <template v-else>
      <template v-for="g in groups" :key="g.key">
        <div class="al-group">{{ g.label }}<span class="al-count">{{ g.items.length }}</span></div>
        <div v-for="item in g.items" :key="item.id" class="al-row"
             @click="selectMode ? $emit('toggle', item.id) : undefined">
          <input v-if="selectMode" type="checkbox" class="al-cb"
                 :checked="selectedIds.has(item.id)"
                 @click.stop="$emit('toggle', item.id)" />
          <span class="al-name">{{ labelOf(item) }}</span>
          <span v-if="!selectMode" class="al-actions" @click.stop>
            <button v-if="showExport" class="al-export" @click="$emit('export', item)">导出 PDF</button>
            <button v-if="showExport" class="al-export-docx" @click="$emit('export-docx', item)">导出 Word</button>
            <button class="al-restore" @click="$emit('restore', item.id)">恢复</button>
          </span>
        </div>
      </template>
      <div v-if="!groups.length" class="al-empty">没有已归档记录</div>
    </template>
  </div>
</template>

<style scoped>
.al { padding: 4px; }
.al-group {
  padding: 8px 10px 4px; font-size: var(--text-xs); font-weight: 600;
  color: var(--color-gray-500); text-transform: uppercase; letter-spacing: 0.6px;
  display: flex; align-items: center;
}
.al-count { margin-left: auto; color: var(--color-gray-400); font-variant-numeric: tabular-nums; }
.al-row {
  padding: 9px 12px; border-radius: var(--radius-base);
  display: flex; align-items: center; gap: 10px; cursor: default;
  color: var(--color-gray-900); font-size: var(--text-md);
}
.al-row:hover { background: var(--color-gray-50); }
.al-cb { width: 14px; height: 14px; flex-shrink: 0; cursor: pointer; }
.al-name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.al-actions { display: flex; gap: 6px; }
.al-actions button {
  padding: 4px 10px; border: 1px solid var(--color-gray-200);
  border-radius: var(--radius-base); background: var(--color-white);
  color: var(--color-gray-700); font-size: var(--text-sm); cursor: pointer;
}
.al-actions button:hover { background: var(--color-gray-100); color: var(--color-gray-900); }
.al-empty { padding: 32px 12px; text-align: center; color: var(--color-gray-400); font-size: var(--text-sm); }
</style>
