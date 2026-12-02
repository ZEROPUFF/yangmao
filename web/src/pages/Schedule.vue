<!-- 定时推送：按时段往发线报的群发固定的领券入口（早餐、外卖、打车……） -->
<script setup>
import { computed, ref, watch } from 'vue'
import { splitList, uid } from '@/lib/settings.js'
import { Delete, Plus, Refresh } from '@element-plus/icons-vue'
import Card from '@/components/Card.vue'
import Hint from '@/components/Hint.vue'
import Num from '@/components/Num.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import { api } from '@/lib/api.js'
import { ask, defaults, toast, ui } from '@/store.js'

const props = defineProps({ active: Boolean })
const tab = ref('slots')
const sch = () => ui.value.schedule
const clone = (x) => JSON.parse(JSON.stringify(x))

const WEEK = [[1, '一'], [2, '二'], [3, '三'], [4, '四'], [5, '五'], [6, '六'], [7, '日']]
const KINDS = [['meituan', '美团'], ['eleme', '饿了么'], ['manual', '手填']]
const LINK_TYPES = {
  meituan: [['1', 'H5 链接'], ['2', 'H5 链接（另一种）'], ['5', '团口令'], ['4', '小程序路径（QQ 点不开）']],
  eleme: [['tb_word', '淘宝口令'], ['ele_word', '闪购 App 口令'], ['h5', '网页短链']],
}
const setDays = (slot, d) => { slot.days = d }

function addSlot() {
  sch().slots.push({ enabled: true, name: '新时段 ' + (sch().slots.length + 1), time: '08:00', days: [1, 2, 3, 4, 5, 6, 7], title: '', texts: [''], links: [], scenes: [], pick_hours: 6, pick_max: 10 })
}
async function removeSlot(i) {
  if (!(await ask({ title: '删除时段', message: '删除「' + sch().slots[i].name + '」？保存后生效。', okText: '删除', danger: true }))) return
  sch().slots.splice(i, 1)
}
async function resetSlots() {
  if (!(await ask({ title: '恢复默认时段', message: '用默认的早餐、午饭、下班、夜宵四段替换现在的全部时段？保存后生效。', okText: '替换', danger: true }))) return
  sch().slots = clone(defaults.push_slots).map(x => ({ enabled: true, days: [1, 2, 3, 4, 5, 6, 7], scenes: [], pick_hours: 6, pick_max: 10, ...x, links: x.links.map(l => ({ enabled: true, act_id: '', link_type: '1', url: '', ...l })) }))
}
function addLink(slot) {
  slot.links.push({ enabled: true, kind: 'meituan', name: '', act_id: '', link_type: '1', url: '' })
}
function onKind(link) {
  link.link_type = link.kind === 'eleme' ? 'tb_word' : '1'
}

// ---- 状态、预览、立即发 ----
const state = ref({ slots: {}, refreshed_at: 0 })
async function loadState() {
  const { data, status } = await api('GET', '/api/schedule/state')
  if (status === 200) state.value = data
}
// 场景词组：页面上还没保存的也一起交给预览 / 立即发
const scenesBody = () => Object.fromEntries(ui.value._scenes.filter(x => x.name.trim()).map(x => [x.name.trim(), splitList(x.kw)]))
const sceneNames = computed(() => ui.value._scenes.map(x => x.name.trim()).filter(Boolean))
function addScene() { ui.value._scenes.push({ _id: uid(), name: '新场景', kw: '' }) }
async function removeScene(i) {
  const name = ui.value._scenes[i].name
  if (!(await ask({ title: '删除场景', message: '删除「' + name + '」？用到它的时段会不再附这类线报。', okText: '删除', danger: true }))) return
  ui.value._scenes.splice(i, 1)
  sch().slots.forEach(x => { x.scenes = (x.scenes || []).filter(n => n !== name) })
}

const preview = ref({ open: false, title: '', text: '', loading: false, waited: 0 })
let previewTimer = null
async function doPreview(slot) {
  preview.value = { open: true, title: slot.name, text: '', loading: true, waited: 0 }
  clearInterval(previewTimer)
  previewTimer = setInterval(() => { preview.value.waited++ }, 1000)
  try {
    const { status, data } = await api('POST', '/api/schedule/preview', { slot: clone(slot), scenes: scenesBody() })
    if (data.ok) {
      const scenes = slot.scenes || []
      preview.value.text = data.text + (scenes.length && !data.picks ? '\n\n（最近 ' + slot.pick_hours + ' 小时没有命中场景的线报，所以没附选品）' : '')
    } else {
      preview.value.text = '预览失败：' + (data.error || ('HTTP ' + status + '，看日志页有没有报错'))
    }
  } catch (e) {
    preview.value.text = '预览失败：' + e.message
  } finally {
    clearInterval(previewTimer)
    preview.value.loading = false
  }
}
const sending = ref('')
async function sendNow(slot) {
  if (!(await ask({ title: '立即发一次', message: '把「' + slot.name + '」现在就发到发线报的群？（用页面上现在的内容，不用先保存）', okText: '发' }))) return
  sending.value = slot.name
  const { data } = await api('POST', '/api/schedule/send-now', { slot: clone(slot), scenes: scenesBody() })
  sending.value = ''
  toast(data.ok ? '已发出' : '没发出去：' + (data.error || ''))
}
const refreshing = ref(false)
async function refreshLinks() {
  refreshing.value = true
  const { data } = await api('POST', '/api/schedule/refresh')
  refreshing.value = false
  toast(data.failed ? `刷新了 ${data.refreshed} 个，失败 ${data.failed} 个（沿用上次的，看日志）` : `刷新了 ${data.refreshed} 个领券链接`)
  loadState()
}

watch(() => props.active, v => { if (v) loadState() }, { immediate: true })
</script>

<template>
  <section class="page">
    <PageHead title="定时推送" desc="到点往发线报的群发一条：早餐、外卖、打车这类每天都能领的券；汇总模式下照发，不进汇总">
      <el-button :icon="Refresh" :loading="refreshing" @click="refreshLinks">刷新领券链接</el-button>
    </PageHead>

    <Card title="总开关">
      <template #actions>
        <Hint placement="left">美团、饿了么入口按活动 ID 用折淘客生成（用淘宝的 SID，不用另外开账号），每天定时重新生成，失败就沿用上次的。<br><br>手填的入口原样发，里面的京东、淘宝、拼多多链接会换成自己的推广链接。改完点底部保存。</Hint>
        <Switch v-model="ui.schedule.enabled" />
      </template>
      <Opt title="每天几点刷新领券链接" desc="活动链接隔一段时间会失效，每天统一重新生成一次">
        <el-time-select v-model="ui.schedule.refresh_at" start="00:00" step="00:30" end="23:30" :clearable="false" style="width:110px" />
      </Opt>
      <Opt title="错过了时刻多久内补发" desc="程序重启错过了，晚这么久以内还发；再晚就当天不发了" unit="分钟">
        <Num v-model="ui.schedule.late_minutes" :min="1" :max="240" />
      </Opt>
    </Card>

    <div class="card fill">
      <el-tabs v-model="tab" class="fill-tabs">
        <el-tab-pane :label="'推送时段（' + ui.schedule.slots.length + '）'" name="slots">
      <div class="hint warn" v-if="!ui.schedule.enabled" style="margin:0 0 10px">总开关关着：下面可以先改好、预览、立即发一次试试，打开总开关并保存后才会按时自动发</div>
      <Card v-for="(slot, i) in ui.schedule.slots" :key="i" :title="slot.time + ' · ' + slot.name">
        <template #actions>
          <el-tag size="small" v-if="(state.slots[slot.name] || {}).sent_today" type="success">今天已发</el-tag>
          <el-button size="small" @click="doPreview(slot)">预览</el-button>
          <el-button size="small" type="primary" plain :loading="sending === slot.name" @click="sendNow(slot)">立即发一次</el-button>
          <el-button size="small" :icon="Delete" text @click="removeSlot(i)" />
          <Switch v-model="slot.enabled" />
        </template>

        <div :class="{ dim: !slot.enabled }">
          <el-form label-position="top">
            <div class="grid three">
              <el-form-item label="名字（每段每天只发一次，按名字记，别重名）"><el-input v-model="slot.name" /></el-form-item>
              <el-form-item label="几点发">
                <el-time-select v-model="slot.time" start="00:00" step="00:15" end="23:45" :clearable="false" style="width:100%" />
              </el-form-item>
              <el-form-item label="星期几发">
                <div class="days">
                  <el-checkbox-group v-model="slot.days" size="small">
                    <el-checkbox-button v-for="[v, n] in WEEK" :key="v" :value="v">{{ n }}</el-checkbox-button>
                  </el-checkbox-group>
                  <el-button link size="small" @click="setDays(slot, [1, 2, 3, 4, 5])">工作日</el-button>
                  <el-button link size="small" @click="setDays(slot, [6, 7])">周末</el-button>
                  <el-button link size="small" @click="setDays(slot, [1, 2, 3, 4, 5, 6, 7])">每天</el-button>
                </div>
              </el-form-item>
            </div>
            <el-form-item label="标题（第一行，放大显示）">
              <el-input v-model="slot.title" placeholder="☀️ 早上好，出门先领券" />
            </el-form-item>
            <el-form-item>
              <template #label>
                <span class="lbl-row">正文（可以写几个版本，每天按顺序换一个；留空只发标题和领券入口）
                  <el-button link type="primary" :icon="Plus" @click="slot.texts.push('')">加一个版本</el-button></span>
              </template>
              <div class="ver" v-for="(t, j) in slot.texts" :key="j">
                <span class="ver-n">{{ j + 1 }}</span>
                <el-input type="textarea" :rows="2" v-model="slot.texts[j]" />
                <el-button :icon="Delete" text @click="slot.texts.splice(j, 1)" />
              </div>
            </el-form-item>
          </el-form>

          <div class="lbl-row" style="margin-bottom:6px"><b style="font-size:13px">领券入口（按顺序排在正文下面）</b>
            <el-button link type="primary" :icon="Plus" @click="addLink(slot)">加一个</el-button></div>
          <div class="link" v-for="(l, j) in slot.links" :key="j" :class="{ off: !l.enabled }">
            <Switch v-model="l.enabled" />
            <el-select v-model="l.kind" style="width:90px" @change="onKind(l)">
              <el-option v-for="[v, n] in KINDS" :key="v" :value="v" :label="n" />
            </el-select>
            <el-input v-model="l.name" placeholder="显示的名字，例如 🍱 美团外卖 天天神券" style="flex:1.2" />
            <template v-if="l.kind !== 'manual'">
              <el-input v-model="l.act_id" :placeholder="l.kind === 'meituan' ? '美团 actId' : '饿了么活动 ID'" style="width:120px" />
              <el-select v-model="l.link_type" style="width:170px">
                <el-option v-for="[v, n] in LINK_TYPES[l.kind]" :key="v" :value="v" :label="n" />
              </el-select>
            </template>
            <el-input v-else v-model="l.url" placeholder="链接或口令（留空就不发这一条）" style="flex:1.5" />
            <el-button :icon="Delete" text @click="slot.links.splice(j, 1)" />
          </div>
          <div class="hint" v-if="!slot.links.length">还没有领券入口</div>

          <div class="picks">
            <div class="lbl-row" style="margin-bottom:6px"><b style="font-size:13px">时段选品（末尾附上最近的相关线报，直接给链接）</b>
              <Hint>标题里有场景词的线报（发出去的、进了汇总的都算），按价格从低到高；20 小时内选过的不再选；没命中就不附。</Hint>
            </div>
            <div class="row" style="flex-wrap:wrap;align-items:center">
              <el-select v-model="slot.scenes" multiple placeholder="不附线报" style="min-width:260px;flex:1">
                <el-option v-for="n in sceneNames" :key="n" :value="n" :label="n" />
              </el-select>
              <span class="hint" style="margin:0">最近</span>
              <Num v-model="slot.pick_hours" :min="1" :max="48" width="80px" />
              <span class="hint" style="margin:0">小时，最多</span>
              <Num v-model="slot.pick_max" :min="1" :max="20" width="80px" />
              <span class="hint" style="margin:0">条</span>
            </div>
          </div>
        </div>
      </Card>

      <div class="row" style="gap:8px;margin-top:4px">
        <el-button :icon="Plus" @click="addSlot">加一个时段</el-button>
        <el-button text @click="resetSlots">恢复默认四段</el-button>
      </div>
        </el-tab-pane>

        <el-tab-pane :label="'场景词组（' + ui._scenes.length + '）'" name="scenes">
      <Card title="场景词组" sub="时段选品按这些词挑线报（只看标题，不分大小写）">
        <template #actions><el-button size="small" :icon="Plus" @click="addScene">加一个场景</el-button></template>
        <div class="scene" v-for="(sc, i) in ui._scenes" :key="sc._id">
          <el-input v-model="sc.name" style="width:120px" />
          <el-input v-model="sc.kw" type="textarea" :rows="2" placeholder="关键词，用逗号分隔" />
          <el-button :icon="Delete" text @click="removeScene(i)" />
        </div>
      </Card>
        </el-tab-pane>

        <el-tab-pane label="活动 ID 参考" name="ids">
      <Card title="常用活动 ID">
        <div class="hint" style="margin:0">
          美团 actId：33 天天神券、7 外卖节、273 闪购红包（529 特惠券包实测生成不了）。美团选「H5 链接」在 QQ 里能点开；「团口令」要复制后打开美团。<br>
          饿了么 activity_id：10144 天天领红包、12698 闪购品牌日。QQ 里打不开阿里系的网页，默认发「淘宝口令」，复制后打开淘宝就进闪购领红包。<br>
          滴滴、花小猪没有接口，用「手填」贴自己的链接。
        </div>
      </Card>
        </el-tab-pane>
      </el-tabs>
    </div>

    <el-dialog v-model="preview.open" :title="'预览 · ' + preview.title" width="520px">
      <div v-if="preview.loading" class="hint">正在生成领券链接和选品…已等 {{ preview.waited }} 秒（选品要转链，第一次可能要十几秒，之后有缓存会快）</div>
      <pre v-else class="d-pre">{{ preview.text }}</pre>
      <div class="hint" style="margin-top:6px">这是纯文字版；群里发的是 Markdown，标题更大、链接可点</div>
    </el-dialog>
  </section>
</template>

<style scoped>
.days { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 8px }
.ver { display: flex; align-items: flex-start; gap: 6px; width: 100%; margin-bottom: 6px }
.ver-n { flex: 0 0 auto; width: 20px; text-align: center; color: var(--muted); font-size: 12px; padding-top: 6px }
.link { display: flex; align-items: center; gap: 6px; padding: 6px 0; border-top: 1px solid var(--line) }
.link.off > :not(:first-child) { opacity: .45 }
.picks { margin-top: 12px; padding-top: 10px; border-top: 1px dashed var(--line) }
.scene { display: flex; align-items: flex-start; gap: 8px; padding: 6px 0; border-top: 1px solid var(--line) }
.d-pre { white-space: pre-wrap; word-break: break-all; background: var(--el-fill-color-light); padding: 8px 10px; border-radius: 6px; font-size: 12px; margin: 0; max-height: 420px; overflow: auto }
</style>
