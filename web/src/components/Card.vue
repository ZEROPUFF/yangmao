<!-- 卡片：标题 + 说明 + 右上角（插槽 actions）+ 内容。toggle 传了 v-model:toggle 时右上角是总开关，关掉时收起内容。
     fill：卡片撑满父容器剩下的高度，内容太长时在卡片里面滚动（父容器要是纵向 flex） -->
<script setup>
import Switch from './Switch.vue'

defineProps({ title: String, sub: String, noBody: Boolean, fill: Boolean })
const toggle = defineModel('toggle', { type: Boolean, default: undefined })
</script>

<template>
  <div class="card" :class="{ fill }">
    <div class="card-h" v-if="title || $slots.actions || toggle !== undefined">
      <h2>{{ title }}<span class="sub" v-if="sub">{{ sub }}</span></h2>
      <div class="card-act">
        <slot name="actions" />
        <Switch v-if="toggle !== undefined" v-model="toggle" :label="true" />
      </div>
    </div>
    <div class="card-scroll" v-if="noBody"><slot /></div>
    <div class="card-b" v-else-if="toggle !== false"><slot /></div>
    <div class="card-off" v-else>已关闭，打开右上角的开关后可以设置</div>
  </div>
</template>
