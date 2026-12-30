<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { papersApi } from '../api/papers'
import { sanitizeMathml } from '../utils/sanitizeMathml'

const props = defineProps<{
  blockId: string
  idx: number
  mathml?: string | null
  kind?: string | null
  mediaStatus?: string | null
  heightEm?: number | null
}>()

const failed = ref(false)
const safeMathml = computed(() => (props.mathml ? sanitizeMathml(props.mathml) : ''))

// inline_img 按后端算出的原始尺寸 height_em 定高（覆盖 .fx-inline 的默认上限），
// 避免单字符小图（x / + / 0 / −）被一刀切拉大。无 height_em 时回退到 class 的固定高。
const imgStyle = computed(() =>
  props.kind === 'inline_img' && props.heightEm
    ? { height: `${props.heightEm}em` }
    : undefined,
)

watch(
  () => [props.blockId, props.idx, props.mediaStatus],
  () => { failed.value = false },
)
</script>

<template>
  <span
    v-if="safeMathml"
    class="fx-mathml"
    v-html="safeMathml"
  />
  <span v-else-if="props.mediaStatus === 'failed'" class="fx-failed">公式生成失败</span>
  <span v-else-if="failed" class="fx-pending">公式生成中</span>
  <img
    v-else
    :class="props.kind === 'inline_img' ? 'fx-inline' : 'fx-img'"
    :style="imgStyle"
    :src="papersApi.formulaPreviewUrl(props.blockId, props.idx)"
    alt="[公式]"
    loading="lazy"
    @error="failed = true"
  />
</template>

<style scoped>
/* 与 backend/paper_splitter/services/image_sizing.py 同步：
   .fx-img    ↔ INLINE_FORMULA_HEIGHT_EM
   .fx-inline ↔ INLINE_IMG_HEIGHT_EM */
.fx-img {
  /* 不强制 height：纯数字单字符 OLE 公式 wmf 原本就只有 19-25px，
     强制拉到 2.2em（≈30px+）会让"50"这种数字明显大于周围文字。
     改用 max-height 限制大公式上限，小公式按 PNG 自然尺寸显示。 */
  max-height: 2.2em;
  height: auto;
  width: auto;
  vertical-align: middle;
  display: inline-block;
}
.fx-inline {
  /* 默认行内安全上限（与 image_sizing.INLINE_IMG_HEIGHT_EM 同步）；
     正常情况 imgStyle 会用 height_em 覆盖成各图的原始尺寸。 */
  height: 1.4em;
  width: auto;
  vertical-align: middle;
  display: inline-block;
}
.fx-mathml {
  display: inline-block;
  vertical-align: baseline;
  padding: 0 2px;
}
.fx-mathml :deep(math) { font-size: 1em; }
.fx-pending {
  display: inline-block;
  vertical-align: middle;
  padding: 0 4px;
  border: 1px dashed #c8a24a;
  color: #8a6418;
  background: #fff8df;
  font-size: 12px;
}
.fx-failed {
  display: inline-block;
  vertical-align: middle;
  padding: 0 4px;
  border: 1px solid #f5b3b3;
  color: #a83434;
  background: #ffe2e2;
  font-size: 12px;
}
</style>
