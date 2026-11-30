<!-- 「原文 → 替换成」的行编辑表。v-model 是 [{k, v, _id}]。表格在自己的区域里滚动 -->
<script setup>
import { Close, Plus } from '@element-plus/icons-vue'
import { mapRows, uid } from '@/lib/settings.js'

const props = defineProps({ keyHint: String, valueHint: String, defaults: Object })
const rows = defineModel({ type: Array, required: true })
const add = () => rows.value.push({ k: '', v: '', _id: uid() })
const reset = () => { rows.value = mapRows(props.defaults) }
</script>

<template>
  <div class="kv">
    <div class="kv-h">
      <slot name="title" />
      <span>
        <el-button link type="primary" v-if="defaults" @click="reset">恢复默认</el-button>
        <el-button link type="primary" :icon="Plus" @click="add">加一行</el-button>
      </span>
    </div>
    <div class="hint" v-if="$slots.hint"><slot name="hint" /></div>
    <div class="kv-rows">
      <div class="kv-row" v-for="(row, i) in rows" :key="row._id">
        <el-input v-model="row.k" :placeholder="keyHint" />
        <span class="arrow">→</span>
        <el-input v-model="row.v" :placeholder="valueHint" />
        <el-button link :icon="Close" title="删除这一行" @click="rows.splice(i, 1)" />
      </div>
      <div class="empty" v-if="!rows.length">没有替换规则</div>
    </div>
  </div>
</template>
