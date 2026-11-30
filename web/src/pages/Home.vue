<script setup>
import { computed, reactive, ref } from 'vue'
import Card from '@/components/Card.vue'
import PageHead from '@/components/PageHead.vue'
import { api } from '@/lib/api.js'
import { ago, codeCls, duration, fmtTime, shortReason } from '@/lib/format.js'
import { label, loadStatus, st, toast, warnings } from '@/store.js'

const n = (...codes) => codes.reduce((a, c) => a + ((st.counters || {})[c] || 0), 0)

// 记录筛选：处理流程里的数字和上面的标签共用
const GROUPS = {
  all: null, sent: ['sent'], filtered: ['text_only', 'thin', 'roundup', 'aff'], duplicate: ['duplicate'],
  ai: ['ai_reject', 'ai_error'], problem: ['no_target', 'send_failed'],
}
const flow = computed(() => [
  { id: null, label: '拉到新线报', n: st.fetched || 0 },
  { id: 'all', label: '命中规则', n: (st.fetched || 0) - n('no_rule') },
  { id: 'filtered', label: '内容过滤掉', n: n(...GROUPS.filtered) },
  { id: 'duplicate', label: '重复跳过', n: n('duplicate'), cls: 'warn' },
  { id: 'ai', label: 'AI 拒绝', n: n('ai_reject', 'ai_error'), cls: 'warn' },
  { id: 'sent', label: '已发送', n: n('sent'), cls: 'ok' },
  { id: 'problem', label: '发送失败/未捕获群', n: n(...GROUPS.problem), cls: n(...GROUPS.problem) ? 'bad' : '' },
])
const recFilters = [
  { id: 'all', label: '全部' }, { id: 'sent', label: '已发送' }, { id: 'ai', label: 'AI 拒绝' },
  { id: 'duplicate', label: '重复' }, { id: 'filtered', label: '内容过滤' }, { id: 'problem', label: '异常' },
]
const recFilter = ref('all')
const filtered = computed(() => {
  const g = GROUPS[recFilter.value]
  return (st.recent || []).filter(r => !g || g.includes(r.code))
})
const open = reactive({})
const key = (r) => r.ref + r.code

const polling = ref(false)
async function pollNow() {
  polling.value = true
  await api('POST', '/api/poll-now')
  toast('已开始拉取，几秒后刷新')
  setTimeout(async () => { await loadStatus(); polling.value = false }, 4000)
}

const testText = ref('线报小助手在线')
const pushing = ref(false)
async function testPush() {
  if (!testText.value.trim()) return
  pushing.value = true
  const { data } = await api('POST', '/api/test-push', { text: testText.value })
  pushing.value = false
  toast(data.ok ? '已发送到群里' : '发送失败：' + (data.error || ''))
}
</script>

<template>
  <section>
    <PageHead title="概览" desc="启动以来的处理情况，数据只在内存里，重启后清零">
      <button class="btn ghost" @click="loadStatus">刷新</button>
      <button class="btn" @click="pollNow" :disabled="polling">{{ polling ? '拉取中…' : '立即拉取一轮' }}</button>
    </PageHead>

    <div class="alert warn" v-if="warnings.length">
      <b>配置提醒</b>
      <ul><li v-for="w in warnings" :key="w">{{ w }}</li></ul>
    </div>
    <div class="alert bad" v-if="st.last_error"><b>最近一次拉取出错：</b>{{ st.last_error }}</div>

    <div class="stats">
      <div class="stat">
        <div class="k">QQ 机器人</div>
        <div class="v" :class="st.ws_online ? 'ok' : 'bad'">{{ st.ws_online ? '在线' : '离线' }}</div>
        <div class="s">AppID {{ st.app_id || '未填' }}</div>
      </div>
      <div class="stat">
        <div class="k">目标群</div>
        <div class="v" :class="st.group_openid_set ? 'ok' : 'bad'">{{ st.group_openid_set ? '已捕获' : '未捕获' }}</div>
        <div class="s">{{ st.group_openid_set ? '消息会发到这个群' : '把机器人拉进群并 @ 它一次' }}</div>
      </div>
      <div class="stat">
        <div class="k">上次拉取</div>
        <div class="v">{{ ago(st.last_poll_at, st.now) }}</div>
        <div class="s">线报酷进度 ID {{ st.seen_id }}</div>
      </div>
      <div class="stat">
        <div class="k">已运行</div>
        <div class="v">{{ duration(st.now - st.started_at) }}</div>
        <div class="s">启动于 {{ fmtTime(st.started_at) }}</div>
      </div>
    </div>

    <Card title="处理流程" sub="每条新线报依次经过下面这些环节，点数字查看对应的记录">
      <div class="flow">
        <template v-for="(f, i) in flow" :key="f.label">
          <div class="ar" v-if="i">›</div>
          <div class="st" :class="[f.cls, { on: f.id && recFilter === f.id, static: !f.id }]" @click="f.id && (recFilter = f.id)">
            <div class="n">{{ f.n }}</div>
            <div class="l">{{ f.label }}</div>
          </div>
        </template>
      </div>
      <div class="hint" style="margin-top:8px">「未命中规则」的线报不进入下面的记录列表（数量太多），只计数。</div>
    </Card>

    <Card :title="'最近处理记录'" :sub="filtered.length + ' 条'" no-body>
      <template #actions>
        <div class="chips">
          <button v-for="f in recFilters" :key="f.id" class="chip" :class="{ on: recFilter === f.id }" @click="recFilter = f.id">{{ f.label }}</button>
        </div>
      </template>
      <div v-if="!filtered.length" class="empty">暂无记录</div>
      <div class="rec" v-for="r in filtered.slice(0, 80)" :key="key(r)" @click="open[key(r)] = !open[key(r)]">
        <div class="top">
          <span class="tag" :class="codeCls(r.code)">{{ label(r.code) }}</span>
          <span class="tag acc" v-if="r.rule">{{ r.rule }}</span>
          <span class="tag" v-if="r.category">{{ r.category }}</span>
          <span class="ti">{{ r.title }}</span>
          <span class="tm">{{ ago(r.at, st.now) }}</span>
        </div>
        <div class="why" v-if="r.code !== 'sent' && r.reason">{{ shortReason(r.reason) }}</div>
        <div class="why" v-if="r.detail">AI：{{ r.detail }}</div>
        <div v-if="open[key(r)]">
          <pre v-if="r.text">{{ r.text }}</pre>
          <div class="why" v-else>（没走到组装消息这一步）</div>
          <div class="why" v-if="r.url"><a :href="r.url" target="_blank" @click.stop>查看原帖</a></div>
        </div>
      </div>
    </Card>

    <Card title="测试推送" sub="直接给群里发一条文字，会做发出前的文字替换">
      <div class="row">
        <input type="text" class="grow" v-model="testText" @keyup.enter="testPush">
        <button class="btn ghost" @click="testPush" :disabled="pushing">发送</button>
      </div>
    </Card>
  </section>
</template>
