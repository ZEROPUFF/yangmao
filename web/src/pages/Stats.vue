<!-- 统计页：已发送线报按商品类别、价格、时间汇总。打开这一页时才查询 -->
<script setup>
import { computed, ref, watch } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import Card from '@/components/Card.vue'
import Hint from '@/components/Hint.vue'
import PageHead from '@/components/PageHead.vue'
import { api } from '@/lib/api.js'
import { toast } from '@/store.js'

const props = defineProps({ active: Boolean })

const days = ref(7)
const s = ref(null)
const loading = ref(false)
const mainSel = ref('')   // 选中的大类，品类表只看这一类

async function load() {
  loading.value = true
  const { data, status } = await api('GET', '/api/stats?days=' + days.value)
  loading.value = false
  if (status !== 200) { toast('读取统计失败：HTTP ' + status); return }
  s.value = data
  if (mainSel.value && !data.by_main.some(m => m.name === mainSel.value)) mainSel.value = ''
}

const yuan = (v, per) => (v == null ? '—' : v + ' 元' + (per ? '（单价）' : ''))
const maxOf = (arr, k = 'count') => Math.max(1, ...arr.map(x => x[k]))
const pct = (n) => (s.value && s.value.total ? Math.round(n / s.value.total * 100) : 0)

const subs = computed(() => (s.value ? s.value.by_sub.filter(x => !mainSel.value || x.main === mainSel.value) : []))
const hourMax = computed(() => (s.value ? Math.max(1, ...s.value.hourly) : 1))
const dailyMax = computed(() => (s.value ? maxOf(s.value.daily) : 1))
// 最忙的时段；一条都没发过时显示「—」（直接 Math.max 空数组会得到 -Infinity）
const busiest = computed(() => {
  if (!s.value || !s.value.hourly.length) return null
  const max = Math.max(...s.value.hourly)
  return max > 0 ? { h: s.value.hourly.indexOf(max), n: max } : null
})

watch(days, load)
watch(() => props.active, v => { if (v) load() }, { immediate: true })
</script>

<template>
  <section class="page">
    <PageHead title="统计" desc="发出去的线报按商品类别、价格、时间汇总。类别由关键词表和 AI 判断，升级前发的只按关键词认">
      <el-radio-group v-model="days">
        <el-radio-button :value="1">今天</el-radio-button>
        <el-radio-button :value="7">近 7 天</el-radio-button>
        <el-radio-button :value="30">近 30 天</el-radio-button>
      </el-radio-group>
      <el-button :icon="Refresh" @click="load" :loading="loading">刷新</el-button>
    </PageHead>

    <template v-if="s">
      <div class="stats">
        <div class="stat">
          <div class="k">发送</div>
          <div class="v">{{ s.total }} 条</div>
          <div class="s">商品 {{ s.goods }} 条，羊毛福利 {{ s.perk }} 条</div>
        </div>
        <div class="stat">
          <div class="k">商品平均价</div>
          <div class="v">{{ yuan(s.avg_price) }}</div>
          <div class="s">按标题里的到手价算，{{ s.priced }} 条；「元/提」这类单价不算在内</div>
        </div>
        <div class="stat">
          <div class="k">未分类</div>
          <div class="v" :class="{ bad: pct(s.unknown) > 20 }">{{ s.unknown }} 条（{{ pct(s.unknown) }}%）</div>
          <div class="s">关键词和 AI 都没认出来的，见右下角</div>
        </div>
        <div class="stat">
          <div class="k">最忙的时段</div>
          <div class="v">{{ busiest ? busiest.h + ' 点' : '—' }}</div>
          <div class="s">{{ busiest ? '这一小时发了 ' + busiest.n + ' 条' : '这段时间没有发送' }}</div>
        </div>
      </div>

      <div class="st-grid">
        <Card title="大类" sub="点一类，右边只看这一类" no-body>
          <div class="bars">
            <div class="bar-row" v-for="m in s.by_main" :key="m.name" :class="{ on: mainSel === m.name }"
              @click="mainSel = mainSel === m.name ? '' : m.name">
              <span class="bl">{{ m.name }}</span>
              <span class="bt"><span class="bf" :style="{ width: m.count / maxOf(s.by_main) * 100 + '%' }"></span></span>
              <span class="bn">{{ m.count }}</span>
              <span class="bp">{{ m.avg == null ? '' : '均 ' + m.avg }}</span>
            </div>
            <el-empty v-if="!s.by_main.length" description="这段时间没有发送记录" :image-size="50" />
          </div>
        </Card>

        <Card :title="mainSel ? mainSel + ' 的品类' : '品类'" :sub="subs.length + ' 个，展开看标题'" no-body>
          <template #actions>
            <Hint placement="left">单价从标题里的规格算（按件、每 100ml；只有重量的不算），同一品类按出现最多的单位比；算不准的标题不计入。</Hint>
            <el-button v-if="mainSel" link type="primary" @click="mainSel = ''">看全部</el-button>
          </template>
          <el-table :data="subs" size="small" height="100%" stripe empty-text="没有记录">
            <el-table-column type="expand">
              <template #default="{ row }">
                <div class="titles"><div v-for="(t, i) in row.titles" :key="i">{{ t }}</div></div>
              </template>
            </el-table-column>
            <el-table-column prop="name" label="品类" min-width="100" />
            <el-table-column prop="main" label="大类" width="90" v-if="!mainSel" />
            <el-table-column prop="count" label="条数" width="60" />
            <el-table-column label="平均价" width="90">
              <template #default="{ row }">{{ row.avg == null ? '—' : row.avg + (row.per_unit ? '/件' : '') }}</template>
            </el-table-column>
            <el-table-column label="最低价" min-width="200" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.min != null"><b>{{ row.min }}{{ row.per_unit ? '/件' : '' }}</b> <span class="hint">{{ row.min_title }}</span></template>
                <template v-else>—</template>
              </template>
            </el-table-column>
            <el-table-column label="平均单价" width="110">
              <template #default="{ row }">
                <template v-if="row.unit_avg != null">{{ row.unit_avg }}元/{{ row.unit }}<span class="hint"> · {{ row.unit_n }} 条</span></template>
                <template v-else>—</template>
              </template>
            </el-table-column>
            <el-table-column label="最低单价" min-width="200" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.unit_min != null"><b>{{ row.unit_min }}元/{{ row.unit }}</b> <span class="hint">{{ row.unit_min_title }}</span></template>
                <template v-else>—</template>
              </template>
            </el-table-column>
          </el-table>
        </Card>

        <Card title="价格分布" sub="商品的到手价（不含单价）" no-body>
          <div class="bars">
            <div class="bar-row static" v-for="b in s.price_buckets" :key="b.label">
              <span class="bl">{{ b.label }}</span>
              <span class="bt"><span class="bf" :style="{ width: b.count / maxOf(s.price_buckets) * 100 + '%' }"></span></span>
              <span class="bn">{{ b.count }}</span>
            </div>
          </div>
          <div class="sub-h">按小时（{{ days === 1 ? '今天' : '这段时间合计' }}）</div>
          <div class="hours">
            <div class="h" v-for="(n, h) in s.hourly" :key="h" :title="h + ' 点：' + n + ' 条'">
              <span class="hb" :style="{ height: n / hourMax * 100 + '%' }"></span>
              <span class="hl">{{ h % 3 === 0 ? h : '' }}</span>
            </div>
          </div>
          <template v-if="days > 1 && s.daily.length > 1">
            <div class="sub-h">按天</div>
            <div class="bars">
              <div class="bar-row static" v-for="d in s.daily" :key="d.day">
                <span class="bl">{{ d.day }}</span>
                <span class="bt"><span class="bf" :style="{ width: d.count / dailyMax * 100 + '%' }"></span></span>
                <span class="bn">{{ d.count }}</span>
              </div>
            </div>
          </template>
        </Card>

        <Card title="未分类的标题" :sub="'最近 ' + s.unknown_titles.length + ' 条，想认出来可以让我加关键词'" no-body>
          <div class="titles pad">
            <div v-for="(t, i) in s.unknown_titles" :key="i">{{ t }}</div>
            <el-empty v-if="!s.unknown_titles.length" description="都认出来了" :image-size="50" />
          </div>
        </Card>
      </div>
    </template>
    <div v-else class="loading">加载中…</div>
  </section>
</template>

<style scoped>
.st-grid { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.6fr); grid-template-rows: minmax(0, 1.3fr) minmax(0, 1fr); gap: 12px }
.st-grid > :deep(.card) { min-height: 0; display: flex; flex-direction: column }
.st-grid :deep(.card-scroll) { flex: 1; min-height: 0; overflow: auto }
.bars { padding: 8px 14px }
.bar-row { display: grid; grid-template-columns: 76px 1fr 40px 56px; align-items: center; gap: 8px; padding: 3px 6px; border-radius: 6px; cursor: pointer; font-size: 13px }
.bar-row.static { cursor: default; grid-template-columns: 76px 1fr 40px }
.bar-row:not(.static):hover { background: var(--el-fill-color-light) }
.bar-row.on { background: var(--el-color-primary-light-9) }
.bl { white-space: nowrap; overflow: hidden; text-overflow: ellipsis }
.bt { height: 10px; background: var(--el-fill-color); border-radius: 5px; overflow: hidden }
.bf { display: block; height: 100%; background: var(--el-color-primary); border-radius: 5px }
.bn { text-align: right; font-variant-numeric: tabular-nums }
.bp { color: var(--el-text-color-secondary); font-size: 12px }
.sub-h { font-size: 12.5px; color: var(--el-text-color-secondary); margin: 6px 20px 2px }
.hours { display: grid; grid-template-columns: repeat(24, 1fr); gap: 3px; height: 80px; padding: 4px 20px 0; align-items: end }
.h { height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center }
.hb { width: 100%; background: var(--el-color-primary-light-3); border-radius: 3px 3px 0 0; min-height: 1px }
.hl { font-size: 10px; color: var(--el-text-color-secondary); height: 14px; line-height: 14px }
.titles { font-size: 12.5px; line-height: 1.7; padding: 4px 16px }
.titles.pad { padding: 8px 16px }
</style>
