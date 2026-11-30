<!-- 多选标签。v-model 是选中的值数组；danger 时选中项显示为红色（用于「排除」） -->
<script setup>
defineProps({ options: { type: Array, required: true }, danger: Boolean })
const model = defineModel({ type: Array, required: true })

function toggle(v) {
  const i = model.value.indexOf(v)
  if (i >= 0) model.value.splice(i, 1)
  else model.value.push(v)
}
</script>

<template>
  <div class="chips">
    <button v-for="c in options" :key="c" type="button" class="chip"
      :class="{ on: model.includes(c), bad: danger && model.includes(c) }" @click="toggle(c)">{{ c }}</button>
  </div>
</template>
