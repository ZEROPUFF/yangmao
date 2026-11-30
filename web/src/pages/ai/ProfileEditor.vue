<!-- 一套 AI 接口的编辑 + 测试连接。直接修改传进来的 profile（store 里 ui._profiles 的一项） -->
<script setup>
import { api } from '@/lib/api.js'
import { profileUsage } from '@/store.js'

const props = defineProps({ profile: Object })
defineEmits(['remove'])
const p = props.profile

async function test() {
  p._busy = true
  p._test = null
  const prof = { base_url: p.base_url, model: p.model, api_key: p.api_key, timeout: p.timeout, temperature: p.temperature, _key_from: p._key_from }
  const { data } = await api('POST', '/api/test-ai', { profile: prof, name: p._key_from })
  p._busy = false
  p._test = data
}
</script>

<template>
  <div>
    <div class="row between" style="margin-bottom:10px">
      <div class="row">
        <b>{{ p.name || '（未命名）' }}</b>
        <span class="tag acc" v-for="u in profileUsage(p.name)" :key="u">{{ u }}</span>
      </div>
      <div class="row">
        <button class="btn ghost sm" @click="test" :disabled="p._busy">{{ p._busy ? '测试中…' : '测试连接' }}</button>
        <button class="btn danger sm" @click="$emit('remove')">删除</button>
      </div>
    </div>
    <div class="grid">
      <div class="field">
        <label>名称</label>
        <input type="text" v-model="p.name">
        <div class="hint warn" v-if="p.name !== p._key_from && p._key_from && profileUsage(p._key_from).length">改名后，引用旧名字的地方也要改</div>
      </div>
      <div class="field"><label>接口地址</label><input type="text" v-model="p.base_url" placeholder="https://…/v1"></div>
      <div class="field"><label>模型</label><input type="text" v-model="p.model"></div>
      <div class="field">
        <label>API Key</label>
        <input type="password" v-model="p.api_key" :placeholder="p.api_key_set ? '已设置（留空不修改）' : '粘贴 Key'" autocomplete="new-password">
      </div>
      <div class="field"><label>超时（秒）</label><input type="number" min="3" v-model.number="p.timeout"></div>
      <div class="field">
        <label>温度</label>
        <input type="number" min="0" max="2" step="0.1" v-model.number="p.temperature">
        <div class="hint">审核固定用 0，这里只影响排版</div>
      </div>
    </div>
    <div v-if="p._test" class="alert tight" :class="p._test.ok ? 'info' : 'bad'">
      <span v-if="p._test.ok">连接正常，用时 {{ p._test.seconds }} 秒，回复：{{ p._test.reply }}</span>
      <span v-else>连接失败<span v-if="p._test.seconds">（{{ p._test.seconds }} 秒）</span>：{{ p._test.error }}</span>
    </div>
  </div>
</template>
