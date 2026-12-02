<script setup>
import { computed, reactive, ref } from 'vue'
import { Promotion, Refresh } from '@element-plus/icons-vue'
import Card from '@/components/Card.vue'
import Hint from '@/components/Hint.vue'
import PageHead from '@/components/PageHead.vue'
import { api } from '@/lib/api.js'
import { ago, codeType, duration, fmtTime, shortReason } from '@/lib/format.js'
import { label, loadStatus, st, toast, warnings } from '@/store.js'

const n = (...codes) => codes.reduce((a, c) => a + ((st.counters || {})[c] || 0), 0)

// 记录筛选：处理流程里的数字和上面的标签共用
const GROUPS = {
  all: null, sent: ['sent', 'queued'],
  filtered: ['text_only', 'thin', 'roundup', 'aff', 'wechat_only'],
  not_ours: ['not_ours', 'search_code', 'qr_code'],
  duplicate: ['duplicate'],
  ai: ['ai_reject', 'ai_error'], problem: ['no_target', 'send_failed'],
}
const flow = computed(() => [
  { id: null, label: '拉到新线报', n: st.fetched || 0 },
  { id: 'all', label: '命中规则', n: (st.fetched || 0) - n('no_rule') },
  { id: 'filtered', label: '内容过滤掉', n: n(...GROUPS.filtered) },
  { id: 'not_ours', label: '别人的推广', n: n(...GROUPS.not_ours), cls: n(...GROUPS.not_ours) ? 'warn' : '' },
  { id: 'duplicate', label: '重复跳过', n: n('duplicate'), cls: 'warn' },
  { id: 'ai', label: 'AI 拒绝', n: n('ai_reject', 'ai_error'), cls: 'warn' },
  { id: 'sent', label: n('queued') ? '已发送 / 进汇总' : '已发送', n: n('sent', 'queued'), cls: 'ok' },
  { id: 'problem', label: '发送失败/未捕获群', n: n(...GROUPS.problem), cls: n(...GROUPS.problem) ? 'bad' : '' },
])
const recFilters = [
  ['all', '全部'], ['sent', '已发送'], ['ai', 'AI 拒绝'], ['duplicate', '重复'], ['not_ours', '别人的推广'], ['filtered', '内容过滤'], ['problem', '异常'],
]
const recFilter = ref('all')
const filtered = computed(() => {
  const g = GROUPS[recFilter.value]
  return (st.recent || []).filter(r => !g || g.includes(r.code))
})
// 转链：每条记录的「转链 成功/总数」，和已发送线报的总成功率（只算京东 / 淘宝 / 拼多多链接）
const PLATFORM = { jd: '京东', taobao: '淘宝', pdd: '拼多多' }
function convTag(r) {
  const links = r.links || []
  if (!links.length) return null
  const ok = links.filter(l => l.ok).length
  const type = ok === links.length ? 'success' : ok ? 'warning' : 'danger'
  const tip = links.map(l => (PLATFORM[l.platform] || l.platform) + (l.ok ? ' 已转' : ' 没转成（保留原链接）')).join('、')
  return { text: '转链 ' + ok + '/' + links.length, type, tip }
}
const convRate = computed(() => {
  const s = st.convert_stats || {}
  let ok = 0, total = 0
  const parts = []
  for (const [p, v] of Object.entries(s)) {
    ok += v.ok
    total += v.total
    parts.push((PLATFORM[p] || p) + ' ' + v.ok + '/' + v.total)
  }
  if (!total) return null
  const pct = Math.round(ok / total * 100)
  return { text: pct + '%（' + ok + '/' + total + '）', cls: pct >= 90 ? 'ok' : pct < 60 ? 'bad' : '', tip: '已发送线报里的电商链接：' + parts.join('，') }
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

const pushOpen = ref(false)
const testText = ref('线报小助手在线')
const pushing = ref(false)
async function testPush() {
  if (!testText.value.trim() || !st.group_openid_set) return
  pushing.value = true
  const { data } = await api('POST', '/api/test-push', { text: testText.value })
  pushing.value = false
  if (data.ok) { toast('已发送到群里'); pushOpen.value = false }
  else toast('发送失败：' + (data.error || ''))
}
</script>

<template>
  <section class="page">
    <PageHead title="概览" desc="启动以来的处理情况，数据只在内存里，重启后清零">
      <el-button :icon="Refresh" @click="loadStatus">刷新</el-button>
      <el-button :icon="Promotion" @click="pushOpen = true">测试推送</el-button>
      <el-button type="primary" @click="pollNow" :loading="polling">立即拉取一轮</el-button>
    </PageHead>

    <el-alert v-if="warnings.length" type="warning" :closable="false" show-icon title="配置提醒" style="margin-bottom:12px;flex:none">
      <ul style="margin:2px 0 0;padding-left:18px"><li v-for="w in warnings" :key="w">{{ w }}</li></ul>
    </el-alert>
    <el-alert v-if="st.last_error" type="error" :closable="false" show-icon :title="'最近一次拉取出错：' + st.last_error" style="margin-bottom:12px;flex:none" />

    <!-- 状态和处理流程压成一条，省出高度给下面的记录列表 -->
    <div class="card summary">
      <div class="mini-stats">
        <span :title="'AppID ' + (st.app_id || '未填')">QQ 机器人 <b :class="st.ws_online ? 'ok' : 'bad'">{{ st.ws_online ? '在线' : '离线' }}</b></span>
        <span :title="st.group_openid_set ? '消息会发到这个群' : '把机器人拉进群并 @ 它一次'">目标群 <b :class="st.group_openid_set ? 'ok' : 'bad'">{{ st.group_openid_set ? '已捕获' : '未捕获' }}</b></span>
        <span :title="'线报酷进度 ID ' + st.seen_id">上次拉取 <b>{{ ago(st.last_poll_at, st.now) }}</b></span>
        <span :title="'启动于 ' + fmtTime(st.started_at)">已运行 <b>{{ duration(st.now - st.started_at) }}</b></span>
        <span :title="convRate ? convRate.tip : '还没有发出带京东 / 淘宝 / 拼多多链接的线报'">转链成功率
          <b :class="convRate && convRate.cls">{{ convRate ? convRate.text : '—' }}</b></span>
      </div>
      <div class="flow compact" title="每条新线报依次经过这些环节，点数字查看对应的记录；「未命中规则」的只计数，不进记录列表">
        <template v-for="(f, i) in flow" :key="f.label">
          <div class="ar" v-if="i">›</div>
          <div class="st" :class="[f.cls, { on: f.id && recFilter === f.id, static: !f.id }]" @click="f.id && (recFilter = f.id)">
            <div class="n">{{ f.n }}</div>
            <div class="l">{{ f.label }}</div>
          </div>
        </template>
      </div>
    </div>

    <Card title="最近处理记录" :sub="filtered.length + ' 条，点一条看发出的消息'" no-body fill>
      <template #actions>
        <el-radio-group v-model="recFilter" size="small">
          <el-radio-button v-for="[id, name] in recFilters" :key="id" :value="id">{{ name }}</el-radio-button>
        </el-radio-group>
      </template>
      <el-empty v-if="!filtered.length" description="暂无记录" :image-size="60" />
      <div class="rec" v-for="r in filtered.slice(0, 120)" :key="key(r)" @click="open[key(r)] = !open[key(r)]">
        <div class="top">
          <el-tag size="small" :type="codeType(r.code)">{{ label(r.code) }}</el-tag>
          <el-tag size="small" v-if="r.rule">{{ r.rule }}</el-tag>
          <el-tag size="small" type="info" v-if="r.category">{{ r.category }}</el-tag>
          <el-tag size="small" effect="plain" v-if="convTag(r)" :type="convTag(r).type" :title="convTag(r).tip">{{ convTag(r).text }}</el-tag>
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

    <el-dialog v-model="pushOpen" title="测试推送" width="460px">
      <el-alert v-if="!st.group_openid_set" type="warning" :closable="false" show-icon title="还没捕获发报群，现在发送一定失败"
        description="把机器人拉进群、在群里 @ 它一次，等状态变成「已捕获」再来；发报群在「群和汇总」页更换。" style="margin-bottom:12px" />
      <div class="hint" style="margin:0 0 8px">
        发到：<b>{{ st.app_id ? 'AppID ' + st.app_id + ' 的' : '' }}发报群</b>
        <el-tag size="small" :type="st.group_openid_set ? 'success' : 'danger'" style="margin-left:6px">{{ st.group_openid_set ? '已捕获' : '未捕获' }}</el-tag>
        <Hint>测试推送走的是后端固定的目标群（发报群），不能在这里临时选别的群；要换群去「群和汇总」页把另一个群设成发报群。<br><br>目前后端只支持发一条纯文字，会做发出前的文字替换，不带图片、不带链接，也不会命中规则或写进处理记录。</Hint>
      </div>
      <el-input v-model="testText" @keyup.enter="testPush" placeholder="群里要看到的文字" />
      <template #footer>
        <el-button @click="pushOpen = false">取消</el-button>
        <el-button type="primary" @click="testPush" :loading="pushing" :disabled="!st.group_openid_set || !testText.trim()">发到发报群</el-button>
      </template>
    </el-dialog>
  </section>
</template>
