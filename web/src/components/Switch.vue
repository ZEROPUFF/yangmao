<!-- 开关。用法：<Switch v-model="x" label="说明文字" />；label 写 true 时显示「已开启 / 已关闭」。
     点开关不会触发外层的点击（例如规则列表里点开关不会切换选中的规则） -->
<script setup>
defineProps({ label: { type: [String, Boolean], default: '' } })
const model = defineModel({ type: Boolean })
</script>

<template>
  <span class="sw" @click.stop>
    <el-switch v-model="model" />
    <span class="t" v-if="label === true">{{ model ? '已开启' : '已关闭' }}</span>
    <span class="t" v-else-if="label || $slots.default"><slot>{{ label }}</slot></span>
  </span>
</template>
