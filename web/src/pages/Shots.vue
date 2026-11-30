<!-- 找图：从线报酷帖子里挑减很多的下单页截图，按日期看、下载。左边日期，右边这一天的图 -->
<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { Delete, Download, Link, Search, VideoPause } from '@element-plus/icons-vue'
import Num from '@/components/Num.vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import { api } from '@/lib/api.js'
import { fmtTime } from '@/lib/format.js'
import { ask, toast } from '@/store.js'

const props = defineProps({ active: Boolean })

const opt = reactive({ pages: 3, min_off: 50, daily_only: true, sent_only: false, rescan: false })
const st = ref({ running: false })
const days = ref([])
const day = ref('')
const items = ref([])
const sortBy = ref('off')
const preview = ref(null)

const imgUrl = (x) => '/api/shots/img/' + encodeURIComponent(x.day || day.value) + '/' + encodeURIComponent(x.file)
const sorted = computed(() => [...items.value].sort((a, b) =>
  sortBy.value === 'off' ? b.off - a.off : sortBy.value === 'price' ? a.final_price - b.final_price : (b.found_at || 0) - (a.found_at || 0)))
const progress = computed(() => {
  const s = st.value
  return s.total ? Math.round(s.done / s.total * 100) : (s.running ? 0 : 100)
})

async function loadStatus() {
  const { data } = await api('GET', '/api/shots/status')
  const wasRunning = st.value.running
  st.value = data
  days.value = data.days || []
  if (!day.value && days.value.length) day.value = days.value[0].day
  if (wasRunning && !data.running) {
    toast(data.error ? '找图结束：' + data.error : '找图结束，选中 ' + (data.kept || 0) + ' 张', data.error && data.error !== '已手动停止' ? 'warning' : 'success')
    loadItems()
  }
}
async function loadItems() {
  if (!day.value) { items.value = []; return }
  const { data } = await api('GET', '/api/shots/list?day=' + encodeURIComponent(day.value))
  items.value = data.items || []
}
watch(day, loadItems)

async function start() {
  const { status, data } = await api('POST', '/api/shots/start', { ...opt, min_off: opt.min_off / 100 })
  if (status !== 200) { toast(data.error || '启动失败'); return }
  await loadStatus()
}
async function stop() {
  await api('POST', '/api/shots/stop')
  loadStatus()
}
async function remove(x) {
  if (!(await ask({ title: '删除素材', message: '删除「' + (x.product || x.file) + '」这张图？删了找不回来，下次找图也不会再收这条帖子。', okText: '删除', danger: true }))) return
  const { data } = await api('POST', '/api/shots/delete', { day: day.value, file: x.file })
  if (data.ok) { items.value = items.value.filter(i => i.file !== x.file); toast('已删除'); loadStatus() }
  else toast(data.error || '删除失败')
}

// 打开这一页时刷新；在跑的时候每 2 秒看一次进度
let timer = null
watch(() => props.active, v => {
  clearInterval(timer)
  if (!v) return
  loadStatus().then(loadItems)
  timer = setInterval(() => { if (st.value.running) loadStatus() }, 2000)
}, { immediate: true })
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <section class="page">
    <PageHead title="找图" desc="从线报酷帖子里挑减得多的下单页截图，按日期存起来，拿去做宣传素材。不会往群里发东西" />

    <div class="card shot-bar">
      <div class="row" style="gap:14px">
        <span class="lbl">扫最新</span><Num v-model="opt.pages" :min="1" :max="30" width="100px" /><span class="hint" style="margin:0">页（每页约 30 条）</span>
        <span class="lbl">减</span><Num v-model="opt.min_off" :min="10" :max="95" :step="5" width="100px" /><span class="hint" style="margin:0">% 以上</span>
        <Switch v-model="opt.daily_only" label="只要日用品" />
        <Switch v-model="opt.sent_only" label="只扫发过群的" />
        <Switch v-model="opt.rescan" label="扫过的也重扫" />
        <span class="grow"></span>
        <el-button v-if="st.running" :icon="VideoPause" @click="stop">停止</el-button>
        <el-button v-else type="primary" :icon="Search" @click="start">开始找图</el-button>
      </div>
      <div v-if="st.running || st.finished_at" class="shot-prog">
        <el-progress :percentage="progress" :stroke-width="8" :status="st.running ? '' : (st.error && st.error !== '已手动停止' ? 'exception' : 'success')" style="width:260px" />
        <span class="hint" style="margin:0">
          {{ st.running ? '正在找…' : '上次 ' + fmtTime(st.finished_at) + ' 跑完' }}
          帖子 {{ st.done }}/{{ st.total }}，有图 {{ st.with_img }} 条，看了 {{ st.images }} 张，下单页 {{ st.order }} 张，<b>选中 {{ st.kept }} 张</b>
          <template v-if="st.img_fail">，{{ st.img_fail }} 张图下载不了</template>
          <template v-if="st.ai_fail">，{{ st.ai_fail }} 张看图失败</template>
          <template v-if="st.error">（{{ st.error }}）</template>
        </span>
      </div>
    </div>

    <div class="split">
      <div class="pane list card">
        <div class="list-h">按日期（帖子发布的日期）</div>
        <div class="rlist">
          <div v-for="d in days" :key="d.day" class="ritem" :class="{ on: d.day === day }" @click="day = d.day">
            <div class="ri-main"><div class="nm">{{ d.day }}</div></div>
            <el-tag size="small" round>{{ d.count }}</el-tag>
          </div>
          <el-empty v-if="!days.length" description="还没有素材，点右上角「开始找图」" :image-size="60" />
        </div>
      </div>

      <div class="pane edit card fill">
        <div class="card-h">
          <h2>{{ day || '素材' }}<span class="sub">{{ items.length }} 张</span></h2>
          <el-radio-group v-model="sortBy" size="small">
            <el-radio-button value="off">减得最多</el-radio-button>
            <el-radio-button value="price">最便宜</el-radio-button>
            <el-radio-button value="new">最新找到</el-radio-button>
          </el-radio-group>
        </div>
        <div class="card-b">
          <el-empty v-if="!items.length" description="这一天没有选中的图" :image-size="60" />
          <div class="shot-grid">
            <div v-for="x in sorted" :key="x.file" class="shot">
              <div class="shot-img" @click="preview = x"><img :src="imgUrl(x)" loading="lazy" :alt="x.product"></div>
              <div class="shot-info">
                <div class="row" style="gap:6px">
                  <el-tag type="danger" effect="dark" size="small">减 {{ Math.round(x.off * 100) }}%</el-tag>
                  <b class="price">¥{{ x.final_price }}</b><s class="hint" style="margin:0">¥{{ x.original_price }}</s>
                </div>
                <div class="shot-name" :title="x.title">{{ x.product || x.title }}</div>
                <el-tag v-if="x.personal_info" type="warning" size="small">图里有别人的个人信息，发之前打码</el-tag>
                <div class="row shot-act">
                  <el-button link type="primary" :icon="Download" tag="a" :href="imgUrl(x)" :download="x.file">下载</el-button>
                  <el-button link :icon="Link" tag="a" :href="x.post" target="_blank">原帖</el-button>
                  <el-button link type="danger" :icon="Delete" @click="remove(x)">删除</el-button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <el-dialog :model-value="!!preview" @update:model-value="preview = null" :title="preview ? (preview.product || preview.title) : ''" width="560px">
      <img v-if="preview" :src="imgUrl(preview)" style="width:100%;border-radius:8px">
      <template #footer v-if="preview">
        <el-button tag="a" :href="preview.post" target="_blank">打开原帖</el-button>
        <el-button type="primary" tag="a" :href="imgUrl(preview)" :download="preview.file">下载原图</el-button>
      </template>
    </el-dialog>
  </section>
</template>
