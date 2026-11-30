<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import { api } from '@/lib/api.js'
import { toast } from '@/store.js'

const props = defineProps({ active: Boolean })

const logs = ref('')
const auto = ref(true)
const filter = ref('')
const errOnly = ref(false)
const box = ref(null)

const ERR_RE = /失败|异常|出错|错误|Error|Traceback|HTTP [45]\d\d/
const lines = computed(() => logs.value.split('\n').filter(l =>
  l && (!filter.value || l.includes(filter.value)) && (!errOnly.value || ERR_RE.test(l))))
const cls = (l) => ERR_RE.test(l) ? 'e' : (/发送结果: HTTP 20|已上线|审核通过/.test(l) ? 's' : '')

async function load() {
  const el = box.value
  const atBottom = !el || el.scrollHeight - el.scrollTop - el.clientHeight < 40
  const { data } = await api('GET', '/api/logs?n=500')
  logs.value = data.logs || ''
  await nextTick()
  if (atBottom && box.value) box.value.scrollTop = box.value.scrollHeight
}
async function clear() {
  if (!confirm('清空日志文件？')) return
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
  <section>
    <PageHead title="日志" desc="最新的在最下面">
      <input type="text" v-model="filter" placeholder="筛选关键字" style="width:160px">
      <Switch v-model="errOnly" label="只看异常" />
      <Switch v-model="auto" label="自动刷新" />
      <button class="btn ghost" @click="load">刷新</button>
      <button class="btn danger" @click="clear">清空</button>
    </PageHead>
    <pre class="logbox" ref="box"><span v-for="(l, i) in lines" :key="i" :class="cls(l)">{{ l + '\n' }}</span></pre>
  </section>
</template>
