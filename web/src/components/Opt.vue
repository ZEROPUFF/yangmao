<!-- 设置行：左边标题和说明，右边控件（默认插槽）。unit 是控件后面的单位，例如「秒」 -->
<script setup>
defineProps({ title: String, desc: String, unit: String })
</script>

<template>
  <div class="opt">
    <div>
      <div class="o-t">{{ title }}</div>
      <div class="o-d" v-if="desc || $slots.desc"><slot name="desc">{{ desc }}</slot></div>
    </div>
    <div class="o-c">
      <slot />
      <span class="hint" v-if="unit">{{ unit }}</span>
    </div>
  </div>
</template>
