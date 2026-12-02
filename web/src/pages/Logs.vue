<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowDown, Delete, Refresh, Search } from '@element-plus/icons-vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import { api } from '@/lib/api.js'
import { ask, toast } from '@/store.js'

const props = defineProps({ active: Boolean })

const logs = ref('')
const auto = ref(true)
const filter = ref('')
const errOnly = ref(false)
const box = ref(null)
// 往上翻了就显示「回到底部」；在底部时自动刷新继续跟着滚
const notBottom = ref(false)
function onScroll() {
  const el = box.value
  if (el) notBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight >= 40
}
function toBottom() {
  const el = box.value
  if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
}

const ERR_RE = /失败|异常|出错|错误|Error|Traceback|HTTP [45]\d\d/
const lines = computed(() => logs.value.split('\n').filter(l =>
  l && (!filter.value || l.includes(filter.value)) && (!errOnly.value || ERR_RE.test(l))))
const cls = (l) => ERR_RE.test(l) ? 'e' : (/发送结果: HTTP 20|已上线|审核通过|排版已应用/.test(l) ? 's' : '')

async function load() {
  const el = box.value
  const atBottom = !el || el.scrollHeight - el.scrollTop - el.clientHeight < 40
  const { data } = await api('GET', '/api/logs?n=500')
  logs.value = data.logs || ''
  await nextTick()
  if (atBottom && box.value) box.value.scrollTop = box.value.scrollHeight
  onScroll()
}
async function clear() {
  if (!(await ask({ title: '清空日志', message: '清空 forwarder.log 里的所有日志？清空后找不回来。', okText: '清空', danger: true }))) return
  await api('POST', '/api/clear-logs')
  logs.value = ''
  toast('日志已清空')
}

// 只在这一页打开时加载和自动刷新
watch(() => props.active, v => { if (v) load() }, { immediate: true })
let timer = null
onMounted(() => { timer = setInterval(() => { if (props.active && auto.value && !document.hidden) load() }, 5000) })
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <section class="page">
    <PageHead title="日志" desc="最新的在最下面">
      <el-input v-model="filter" placeholder="筛选关键字" :prefix-icon="Search" clearable style="width:180px" />
      <Switch v-model="errOnly" label="只看异常" />
      <Switch v-model="auto" label="自动刷新" />
      <el-button :icon="Refresh" @click="load">刷新</el-button>
      <el-button type="danger" plain :icon="Delete" @click="clear">清空</el-button>
    </PageHead>
    <div class="logwrap">
      <pre class="logbox" ref="box" @scroll.passive="onScroll"><span v-for="(l, i) in lines" :key="i" :class="cls(l)">{{ l + '\n' }}</span></pre>
      <el-button v-if="notBottom" class="log-bottom" type="primary" size="small" :icon="ArrowDown" @click="toBottom">回到底部</el-button>
    </div>
  </section>
</template>
