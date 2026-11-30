<!-- 一套 AI 接口的编辑 + 测试连接。直接修改传进来的 profile（store 里 ui._profiles 的一项） -->
<script setup>
import { Delete } from '@element-plus/icons-vue'
import Num from '@/components/Num.vue'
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
  <div class="prof">
    <div class="prof-h">
      <div class="row">
        <b>{{ p.name || '（未命名）' }}</b>
        <el-tag v-for="u in profileUsage(p.name)" :key="u" size="small">{{ u }}</el-tag>
        <el-tag v-if="!profileUsage(p.name).length" size="small" type="info">没被使用</el-tag>
      </div>
      <div class="row">
        <el-button size="small" @click="test" :loading="p._busy">测试连接</el-button>
        <el-button size="small" type="danger" plain :icon="Delete" @click="$emit('remove')">删除</el-button>
      </div>
    </div>
    <el-form label-position="top">
      <div class="grid prof-grid">
        <el-form-item label="名称">
          <el-input v-model="p.name" />
          <div class="hint warn" v-if="p.name !== p._key_from && p._key_from && profileUsage(p._key_from).length">改名后，引用旧名字的地方也要改</div>
        </el-form-item>
        <el-form-item label="接口地址"><el-input v-model="p.base_url" placeholder="https://…/v1" /></el-form-item>
        <el-form-item label="模型"><el-input v-model="p.model" /></el-form-item>
        <el-form-item label="API Key">
          <el-input type="password" show-password v-model="p.api_key" :placeholder="p.api_key_set ? '已设置（留空不修改）' : '粘贴 Key'" autocomplete="new-password" />
        </el-form-item>
        <el-form-item label="超时（秒） / 温度">
          <div class="row" style="flex-wrap:nowrap;gap:6px;width:100%">
            <Num v-model="p.timeout" :min="3" width="50%" />
            <Num v-model="p.temperature" :min="0" :max="2" :step="0.1" width="50%" />
          </div>
        </el-form-item>
      </div>
    </el-form>
    <el-alert v-if="p._test" :type="p._test.ok ? 'success' : 'error'" :closable="false" style="margin-top:-6px"
      :title="p._test.ok ? '连接正常，用时 ' + p._test.seconds + ' 秒，回复：' + p._test.reply
        : '连接失败' + (p._test.seconds ? '（' + p._test.seconds + ' 秒）' : '') + '：' + p._test.error" />
  </div>
</template>
