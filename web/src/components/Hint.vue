<!-- 大段说明收成问号图标，悬浮看全文。用法：标题或短句后面跟 <Hint>大段文字</Hint>，也支持 text="..." -->
<script setup>
import { QuestionFilled } from '@element-plus/icons-vue'

defineProps({ text: String, placement: { type: String, default: 'top' } })
</script>

<template>
  <el-tooltip :placement="placement" effect="light" popper-class="hint-pop" :show-after="80">
    <template #content><slot>{{ text }}</slot></template>
    <el-icon class="hint-icon"><QuestionFilled /></el-icon>
  </el-tooltip>
</template>

<style scoped>
.hint-icon {
  color: var(--faint);
  cursor: help;
  font-size: 14px;
  vertical-align: -2px;
  margin-left: 5px;
  transition: color .12s ease
}

.hint-icon:hover {
  color: var(--accent)
}
</style>
