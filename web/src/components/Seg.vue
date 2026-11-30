<!-- 分段单选。用法：<Seg v-model="x" :options="[['title','只看标题'],['all','标题 + 正文']]" /> -->
<script setup>
defineProps({ options: { type: Array, required: true }, size: { type: String, default: 'default' } })
const model = defineModel()
</script>

<template>
  <el-radio-group v-model="model" :size="size">
    <el-radio-button v-for="[value, text] in options" :key="String(value)" :value="value">{{ text }}</el-radio-button>
  </el-radio-group>
</template>
