<!-- 数据页：只读查看 data.db（发送记录、各来源拉取进度）。打开这一页时才查询 -->
<script setup>
import { reactive, ref, watch } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'
import Card from '@/components/Card.vue'
import PageHead from '@/components/PageHead.vue'
import { api } from '@/lib/api.js'
import { fmtTime } from '@/lib/format.js'
import { toast } from '@/store.js'

const props = defineProps({ active: Boolean })

const summary = ref(null)
const q = reactive({ text: '', rule: '', page: 1, size: 50 })
const res = reactive({ rows: [], total: 0, rules: [], loading: false })

const fmtSize = (b) => (b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB')

async function loadSummary() {
  const { data, status } = await api('GET', '/api/db/summary')
  if (status === 200) summary.value = data
  else toast('读取数据库失败：' + (data.error || 'HTTP ' + status))
}
async function loadSent() {
  res.loading = true
  const p = new URLSearchParams({ q: q.text, rule: q.rule, page: q.page, size: q.size })
  const { data, status } = await api('GET', '/api/db/sent?' + p)
  res.loading = false
  if (status !== 200) { toast('读取发送记录失败：HTTP ' + status); return }
  Object.assign(res, { rows: data.rows, total: data.total, rules: data.rules })
}
const reload = () => { loadSummary(); loadSent() }
function search() { q.page = 1; loadSent() }

let timer = null
function onText() { clearTimeout(timer); timer = setTimeout(search, 300) }

watch(() => props.active, v => { if (v) reload() }, { immediate: true })
</script>

<template>
  <section class="page">
    <PageHead title="数据" desc="data.db 里存的东西，只能看不能改：发送成功的记录（去重拿它比对）和各来源的拉取进度">
      <el-button :icon="Refresh" @click="reload">刷新</el-button>
    </PageHead>

    <div class="stats" v-if="summary">
      <div class="stat">
        <div class="k">发送记录</div>
        <div class="v">{{ summary.sent }} 条</div>
        <div class="s">只保留最近 {{ summary.keep_days }} 天，更早的自动删除</div>
      </div>
      <div class="stat">
        <div class="k">最早 / 最近一条</div>
        <div class="v" style="font-size:14px;line-height:27px">{{ fmtTime(summary.first_sent) }}</div>
        <div class="s">最近 {{ fmtTime(summary.last_sent) }}</div>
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

    <Card title="发送记录" :sub="'共 ' + res.total + ' 条'" no-body fill>
      <template #actions>
        <el-input v-model="q.text" placeholder="搜标题" :prefix-icon="Search" clearable style="width:220px" @input="onText" @clear="search" />
        <el-select v-model="q.rule" placeholder="全部规则" clearable :value-on-clear="''" style="width:150px" @change="search">
          <el-option v-for="r in res.rules" :key="r" :label="r" :value="r" />
        </el-select>
      </template>
      <div class="table-box">
        <el-table :data="res.rows" v-loading="res.loading" height="100%" stripe size="small" empty-text="没有记录">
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
        <el-pagination v-model:current-page="q.page" v-model:page-size="q.size" :total="res.total" :page-sizes="[50, 100, 200]"
          layout="total, sizes, prev, pager, next" background small @current-change="loadSent" @size-change="search" />
      </div>
    </Card>
  </section>
</template>
