<!-- 分段单选。用法：<Seg v-model="x" :options="[['title','只看标题'],['all','标题 + 正文']]" /> -->
<script setup>
defineProps({ options: { type: Array, required: true } })
const model = defineModel()
</script>

<template>
  <div class="seg">
    <button v-for="[value, text] in options" :key="value" type="button" :class="{ on: model === value }"
      @click="model = value">{{ text }}</button>
  </div>
</template>
