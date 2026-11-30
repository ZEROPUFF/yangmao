<!-- 数字输入。清空时回到最小值（不会变成空值导致保存失败） -->
<script setup>
const props = defineProps({
  min: { type: Number, default: 0 },
  max: { type: Number, default: Infinity },
  step: { type: Number, default: 1 },
  width: { type: String, default: '130px' },
})
const model = defineModel({ type: Number })
</script>

<template>
  <el-input-number v-model="model" :min="props.min" :max="props.max" :step="props.step" :value-on-clear="props.min"
    controls-position="right" :style="{ width: props.width }" />
</template>
