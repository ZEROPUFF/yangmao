<!-- 「原文 → 替换成」的行编辑表。v-model 是 [{k, v, _id}] -->
<script setup>
import { mapRows, uid } from '@/lib/settings.js'

const props = defineProps({ keyHint: String, valueHint: String, defaults: Object })
const rows = defineModel({ type: Array, required: true })
const add = () => rows.value.push({ k: '', v: '', _id: uid() })
const reset = () => { rows.value = mapRows(props.defaults) }
</script>

<template>
  <div>
    <div class="row" style="justify-content:space-between;margin-bottom:6px">
      <slot name="title" />
      <span class="row">
        <button class="icon-btn" v-if="defaults" @click="reset">恢复默认</button>
        <button class="icon-btn" @click="add">＋ 加一行</button>
      </span>
    </div>
    <div class="hint" style="margin-bottom:8px" v-if="$slots.hint"><slot name="hint" /></div>
    <table class="kv-table">
      <tr v-for="(row, i) in rows" :key="row._id">
        <td><input type="text" v-model="row.k" :placeholder="keyHint"></td>
        <td style="width:20px;color:var(--faint)">→</td>
        <td><input type="text" v-model="row.v" :placeholder="valueHint"></td>
        <td><button class="icon-btn" @click="rows.splice(i, 1)">✕</button></td>
      </tr>
    </table>
  </div>
</template>
