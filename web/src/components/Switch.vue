<!-- 开关。用法：<Switch v-model="x" label="说明文字" />；label 写 true 时显示「已开启 / 已关闭」 -->
<script setup>
defineProps({ label: { type: [String, Boolean], default: '' } })
const model = defineModel({ type: Boolean })
</script>

<template>
  <label class="sw" @click.stop>
    <input type="checkbox" v-model="model">
    <span class="tr"></span>
    <span class="t" v-if="label === true">{{ model ? '已开启' : '已关闭' }}</span>
    <span class="t" v-else-if="label"><slot>{{ label }}</slot></span>
  </label>
</template>
