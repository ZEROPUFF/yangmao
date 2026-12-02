<!-- 数据页：查看 data.db。处理记录（每条线报怎么处理的）、发送记录（去重比对用）、各来源拉取进度。打开这一页时才查询 -->
<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'
import Card from '@/components/Card.vue'
import Num from '@/components/Num.vue'
import PageHead from '@/components/PageHead.vue'
import { api } from '@/lib/api.js'
import { codeType, fmtTime, shortReason } from '@/lib/format.js'
import { toast, ui } from '@/store.js'

const props = defineProps({ active: Boolean })

const view = ref('posts')
const summary = ref(null)
const fmtSize = (b) => (b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB')
const PLATFORM = { jd: '京东', taobao: '淘宝', pdd: '拼多多' }

async function loadSummary() {
  const { data, status } = await api('GET', '/api/db/summary')
  if (status === 200) summary.value = data
  else toast('读取数据库失败：' + (data.error || 'HTTP ' + status))
}

// ---- 处理记录 ----
const pq = reactive({ text: '', code: '', page: 1, size: 50 })
const posts = reactive({ rows: [], total: 0, codes: {}, labels: {}, loading: false })
const label = (c) => c === 'convert_fail' ? '转链有失败' : (posts.labels[c] || c)
const codeOptions = computed(() => {
  const order = ['sent', 'convert_fail', 'no_rule', 'not_ours', 'search_code', 'qr_code', 'duplicate', 'ai_reject', 'ai_error', 'text_only', 'thin', 'aff', 'roundup', 'wechat_only', 'no_target', 'send_failed']
  const rank = (k) => (order.includes(k) ? order.indexOf(k) : order.length)
  const keys = Object.keys(posts.codes).sort((a, b) => rank(a) - rank(b))
  return keys.filter(k => posts.codes[k]).map(k => ({ value: k, label: label(k) + '（' + posts.codes[k] + '）' }))
})
async function loadPosts() {
  posts.loading = true
  const p = new URLSearchParams({ q: pq.text, code: pq.code, page: pq.page, size: pq.size })
  const { data, status } = await api('GET', '/api/db/posts?' + p)
  posts.loading = false
  if (status !== 200) { toast('读取处理记录失败：HTTP ' + status); return }
  Object.assign(posts, { rows: data.rows, total: data.total, codes: data.codes, labels: data.labels })
}
function convTag(links) {
  const shop = (links || []).filter(l => l.ok !== null && l.ok !== undefined)
  if (!shop.length) return null
  const ok = shop.filter(l => l.ok).length
  return { text: '转链 ' + ok + '/' + shop.length, type: ok === shop.length ? 'success' : ok ? 'warning' : 'danger' }
}

// 详情
const detail = ref(null)
const detailOpen = ref(false)
async function openPost(row) {
  const { data, status } = await api('GET', '/api/db/posts/' + row.id)
  if (status !== 200) { toast(data.error || '读取失败'); return }
  detail.value = data
  detailOpen.value = true
}
const hms = (t) => new Date(t * 1000).toLocaleTimeString()
const isBad = (m) => /失败|异常|出错|错误|不合格|未成功|HTTP [45]\d\d/.test(m)

// ---- 发送记录 ----
const sq = reactive({ text: '', rule: '', page: 1, size: 50 })
const sent = reactive({ rows: [], total: 0, rules: [], loading: false })
async function loadSent() {
  sent.loading = true
  const p = new URLSearchParams({ q: sq.text, rule: sq.rule, page: sq.page, size: sq.size })
  const { data, status } = await api('GET', '/api/db/sent?' + p)
  sent.loading = false
  if (status !== 200) { toast('读取发送记录失败：HTTP ' + status); return }
  Object.assign(sent, { rows: data.rows, total: data.total, rules: data.rules })
}

const loadList = () => (view.value === 'posts' ? loadPosts() : loadSent())
const reload = () => { loadSummary(); loadList() }
function search() { if (view.value === 'posts') pq.page = 1; else sq.page = 1; loadList() }
let timer = null
function onText() { clearTimeout(timer); timer = setTimeout(search, 300) }

watch(view, loadList)
watch(() => props.active, v => { if (v) reload() }, { immediate: true })
</script>

<template>
  <section class="page">
    <PageHead title="数据" desc="data.db 里存的东西：每条线报的处理记录、发送记录（去重拿它比对）、各来源的拉取进度">
      <el-radio-group v-model="view">
        <el-radio-button value="posts">处理记录</el-radio-button>
        <el-radio-button value="sent">发送记录</el-radio-button>
      </el-radio-group>
      <el-button :icon="Refresh" @click="reload">刷新</el-button>
    </PageHead>

    <div class="stats" v-if="summary">
      <div class="stat">
        <div class="k">处理记录</div>
        <div class="v">{{ summary.posts }} 条</div>
        <div class="s" v-if="ui">保留
          <Num v-model="ui.storage.records_days" :min="1" :max="365" width="90px" size="small" /> 天，改完点底部保存
        </div>
      </div>
      <div class="stat">
        <div class="k">发送记录</div>
        <div class="v">{{ summary.sent }} 条</div>
        <div class="s">只保留最近 {{ summary.keep_days }} 天，最近一条 {{ fmtTime(summary.last_sent) }}</div>
      </div>
      <div class="stat">
        <div class="k">拉取进度</div>
        <div class="v" style="font-size:14px;line-height:27px">
          <span v-for="c in summary.cursors_list" :key="c.source" style="margin-right:12px">{{ c.source }}：{{ c.cursor }}</span>
          <span v-if="!summary.cursors_list.length">还没开始</span>
        </div>
        <div class="s" v-for="c in summary.cursors_list.slice(0, 1)" :key="c.source">更新于 {{ fmtTime(c.updated_at) }}</div>
      </div>
      <div class="stat">
        <div class="k">数据库文件</div>
        <div class="v">{{ fmtSize(summary.size) }}</div>
        <div class="s" :title="summary.path">{{ summary.path }}</div>
      </div>
    </div>

    <Card v-if="view === 'posts'" title="处理记录" :sub="'共 ' + posts.total + ' 条，点一行看详情'" no-body fill>
      <template #actions>
        <el-input v-model="pq.text" placeholder="搜标题或编号" :prefix-icon="Search" clearable style="width:220px" @input="onText" @clear="search" />
        <el-select v-model="pq.code" placeholder="全部结果" clearable :value-on-clear="''" style="width:170px" @change="search">
          <el-option v-for="o in codeOptions" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>
      </template>
      <div class="table-box">
        <el-table :data="posts.rows" v-loading="posts.loading" height="100%" stripe size="small" empty-text="没有记录"
          row-class-name="clickable" @row-click="openPost">
          <el-table-column label="处理时间" width="160">
            <template #default="{ row }">{{ fmtTime(row.updated_at) }}</template>
          </el-table-column>
          <el-table-column label="结果" width="150">
            <template #default="{ row }">
              <el-tag size="small" :type="codeType(row.code)">{{ label(row.code) }}</el-tag>
              <el-tag size="small" effect="plain" v-if="convTag(row.links)" :type="convTag(row.links).type" style="margin-left:4px">{{ convTag(row.links).text }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="规则" width="110">
            <template #default="{ row }"><el-tag size="small" v-if="row.rule">{{ row.rule }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="title" label="标题" min-width="260" show-overflow-tooltip />
          <el-table-column label="原因" min-width="200" show-overflow-tooltip>
            <template #default="{ row }">{{ shortReason(row.reason) }}</template>
          </el-table-column>
          <el-table-column label="编号" width="150">
            <template #default="{ row }">{{ row.source_id }}<span v-if="row.attempts > 1" class="hint">（{{ row.attempts }} 次）</span></template>
          </el-table-column>
        </el-table>
      </div>
      <div class="table-foot">
        <el-pagination v-model:current-page="pq.page" v-model:page-size="pq.size" :total="posts.total" :page-sizes="[50, 100, 200]"
          layout="total, sizes, prev, pager, next" background small @current-change="loadPosts" @size-change="search" />
      </div>
    </Card>

    <Card v-else title="发送记录" :sub="'共 ' + sent.total + ' 条'" no-body fill>
      <template #actions>
        <el-input v-model="sq.text" placeholder="搜标题" :prefix-icon="Search" clearable style="width:220px" @input="onText" @clear="search" />
        <el-select v-model="sq.rule" placeholder="全部规则" clearable :value-on-clear="''" style="width:150px" @change="search">
          <el-option v-for="r in sent.rules" :key="r" :label="r" :value="r" />
        </el-select>
      </template>
      <div class="table-box">
        <el-table :data="sent.rows" v-loading="sent.loading" height="100%" stripe size="small" empty-text="没有记录">
          <el-table-column label="发送时间" width="170">
            <template #default="{ row }">{{ fmtTime(row.sent_at) }}</template>
          </el-table-column>
          <el-table-column label="规则" width="110">
            <template #default="{ row }"><el-tag size="small">{{ row.rule }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="title" label="标题" min-width="280" show-overflow-tooltip />
          <el-table-column label="来源" width="170">
            <template #default="{ row }">{{ row.source }}#{{ row.source_id }}</template>
          </el-table-column>
          <el-table-column prop="fingerprint" label="去重用的标题指纹" min-width="200" show-overflow-tooltip />
        </el-table>
      </div>
      <div class="table-foot">
        <el-pagination v-model:current-page="sq.page" v-model:page-size="sq.size" :total="sent.total" :page-sizes="[50, 100, 200]"
          layout="total, sizes, prev, pager, next" background small @current-change="loadSent" @size-change="search" />
      </div>
    </Card>

    <el-drawer v-model="detailOpen" size="560px" :title="detail ? detail.title : ''">
      <template v-if="detail">
        <div class="d-tags">
          <el-tag size="small" :type="codeType(detail.code)">{{ label(detail.code) }}</el-tag>
          <el-tag size="small" v-if="detail.rule">{{ detail.rule }}</el-tag>
          <el-tag size="small" type="info" v-if="detail.category">{{ detail.category }}</el-tag>
          <span class="hint">{{ detail.source }}#{{ detail.source_id }} · {{ fmtTime(detail.updated_at) }}
            <template v-if="detail.attempts > 1">· 处理了 {{ detail.attempts }} 次</template></span>
          <a v-if="detail.url" :href="detail.url" target="_blank">原帖</a>
        </div>
        <div class="d-why" v-if="detail.reason">{{ shortReason(detail.reason) }}</div>
        <div class="d-why" v-if="detail.detail">AI 审核：{{ detail.detail }}</div>

        <div class="d-h" v-if="detail.links.length">链接（{{ detail.links.length }}）</div>
        <div class="d-link" v-for="l in detail.links" :key="l.original">
          <el-tag size="small" effect="plain" :type="l.ok === null ? 'info' : l.ok ? 'success' : 'danger'">
            {{ (PLATFORM[l.platform] || '其他') + (l.ok === null ? ' 原样' : l.ok ? ' 已转' : ' 没转成') }}</el-tag>
          <div class="mono">{{ l.original }}<template v-if="l.url"><br>→ {{ l.url }}</template>
            <template v-if="l.extra"><br>{{ l.extra }}</template>
            <template v-if="l.commission"><br><b style="color:var(--accent)">佣金 {{ l.commission }}</b></template></div>
        </div>

        <div class="d-h">处理过程（{{ detail.events.length }}）</div>
        <div class="d-ev" v-for="(e, i) in detail.events" :key="i" :class="{ bad: isBad(e[1]) }">
          <span class="t">{{ hms(e[0]) }}</span>{{ shortReason(e[1]) }}
        </div>
        <div class="hint" v-if="!detail.events.length">没有日志（例如没命中规则的线报不写日志）</div>

        <template v-if="detail.text">
          <div class="d-h">发出的消息</div>
          <pre class="d-pre">{{ detail.text }}</pre>
        </template>
        <div class="d-h">原文</div>
        <pre class="d-pre">{{ detail.raw || '（空）' }}</pre>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.d-tags { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 8px }
.d-why { color: var(--el-text-color-regular); margin: 4px 0; font-size: 13px }
.d-h { font-weight: 600; margin: 16px 0 6px; font-size: 13px }
.d-link { display: flex; gap: 8px; align-items: flex-start; margin-bottom: 6px; font-size: 12px }
.d-link .mono { word-break: break-all; line-height: 1.5 }
.d-ev { font-size: 12px; line-height: 1.6; word-break: break-all; padding: 1px 0 }
.d-ev .t { color: var(--el-text-color-secondary); margin-right: 8px; font-variant-numeric: tabular-nums }
.d-ev.bad { color: var(--el-color-danger) }
.d-pre { white-space: pre-wrap; word-break: break-all; background: var(--el-fill-color-light); padding: 8px 10px; border-radius: 6px; font-size: 12px; margin: 0; max-height: 320px; overflow: auto }
:deep(.clickable) { cursor: pointer }
</style>
