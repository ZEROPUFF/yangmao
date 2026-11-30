<!-- 卡片：标题 + 说明 + 右上角（插槽 actions）+ 内容。toggle 传了 v-model:toggle 时右上角是总开关，关掉时收起内容 -->
<script setup>
import Switch from './Switch.vue'

defineProps({ title: String, sub: String, noBody: Boolean })
const toggle = defineModel('toggle', { type: Boolean, default: undefined })
</script>

<template>
  <div class="card">
    <div class="card-h">
      <h2>{{ title }}<span class="sub" v-if="sub">{{ sub }}</span></h2>
      <slot name="actions">
        <Switch v-if="toggle !== undefined" v-model="toggle" :label="true" />
      </slot>
    </div>
    <slot v-if="noBody" />
    <div class="card-b" v-else-if="toggle !== false"><slot /></div>
  </div>
</template>
