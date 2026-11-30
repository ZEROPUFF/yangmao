// 全页面共用的状态：配置（正在编辑的那份）、运行状态、提示。各页面直接 import 使用。
import { computed, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from './lib/api.js'
import { fromUI, toUI } from './lib/settings.js'

export const ui = ref(null)                 // 正在编辑的配置（页面结构）
export const defaults = reactive({
  review_prompt: '', layout_prompt: '', normalize_map: {}, obfuscate_map: {}, noise_patterns: [],
  aff_params: [], aff_url_patterns: [], aff_text_patterns: [],
})
export const ruleIndex = ref(0)             // 规则页当前选中第几条（按位置记，保存后各条的 _id 会重新生成）
export const warnings = ref([])             // 后端给的配置提醒
export const saveErrors = ref([])
export const saving = ref(false)
export const st = reactive({                // /api/status
  ws_online: false, group_openid_set: false, counters: {}, recent: [], categories: [], outcome_labels: {},
  convert_stats: {}, cursors: {}, now: Date.now() / 1000, started_at: 0, last_poll_at: 0, fetched: 0, seen_id: 0, app_id: '', last_error: '',
})

let saved = null
const baseline = ref('')
export const dirty = computed(() => !!ui.value && JSON.stringify(fromUI(ui.value)) !== baseline.value)

// ---- 提示 ----
// type 不传时按文字猜：带「失败、没填、重复…」的用警告色，其余用成功色
export function toast(msg, type) {
  type = type || (/失败|错误|出错|不能|没填|重复|先填|连不上/.test(msg) ? 'warning' : 'success')
  ElMessage({ message: msg, type, grouping: true, duration: type === 'warning' ? 4000 : 2400 })
}

// ---- 确认框（代替浏览器的 confirm）----
// 用法：if (!(await ask({ title: '删除规则', message: '…', okText: '删除', danger: true }))) return
export async function ask({ title = '确认', message = '', okText = '确定', danger = false } = {}) {
  try {
    await ElMessageBox.confirm(message, title, {
      confirmButtonText: okText,
      cancelButtonText: '取消',
      type: danger ? 'warning' : 'info',
      confirmButtonType: danger ? 'danger' : 'primary',
      autofocus: true,
    })
    return true
  } catch {
    return false // 点了取消、✕ 或按了 Esc
  }
}

// ---- 配置 ----
function apply(settings, warns) {
  saved = settings
  ui.value = toUI(settings)
  baseline.value = JSON.stringify(fromUI(ui.value))
  warnings.value = warns || []
  saveErrors.value = []
}

export async function loadSettings() {
  const { data } = await api('GET', '/api/settings')
  if (!data.settings) { toast(data.error || '读取配置失败'); return false }
  Object.assign(defaults, data.defaults || {})
  apply(data.settings, data.warnings)
  return true
}

export async function resetUI() {
  if (!(await ask({ title: '撤销修改', message: '所有页面上还没保存的修改都会丢掉，恢复成上次保存的样子。', okText: '撤销', danger: true }))) return
  apply(saved, warnings.value)
  toast('已撤销修改')
}

// 返回要跳转去修正的页面 id，或 null
export async function save() {
  const names = ui.value._profiles.map(p => p.name.trim())
  if (names.some(n => !n)) { toast('有 AI 接口没填名称'); return 'ai' }
  if (new Set(names).size !== names.length) { toast('AI 接口名称有重复'); return 'ai' }
  if (ui.value.rules.some(r => !String(r.name || '').trim())) { toast('有规则没填名称'); return 'rules' }
  saving.value = true
  const { status, data } = await api('PUT', '/api/settings', { settings: fromUI(ui.value) })
  saving.value = false
  if (status === 200 && data.ok) {
    apply(data.settings, data.warnings)
    toast('已保存，立即生效')
    loadStatus()
  } else {
    saveErrors.value = data.errors || [{ loc: '', msg: data.error || '保存失败（HTTP ' + status + '）' }]
  }
  return null
}

// ---- 状态 ----
export async function loadStatus() {
  const { status, data } = await api('GET', '/api/status')
  if (status === 200) Object.assign(st, data)
}

export const label = (c) => (st.outcome_labels || {})[c] || c

// 规则编辑、试一试用：线报酷的分类（最近见过的 + 常见的 + 规则里已经写了的）
export const allCategories = computed(() => {
  const set = new Set(st.categories || [])
    ;['好单线报', '微博线报', '赚客吧', '新赚吧', '小嘀咕', '酷安', '爱Q生活网'].forEach(c => set.add(c))
    ; (ui.value ? ui.value.rules : []).forEach(r => {
      r.match.categories.forEach(c => set.add(c))
      r.match.exclude_categories.forEach(c => set.add(c))
    })
  return [...set]
})

// 一套 AI 接口被哪些地方用到
export function profileUsage(name) {
  if (!ui.value || !name) return []
  const u = []
  const ai = ui.value.ai
  if (ai.review.profile === name) u.push('审核默认')
  if (ai.layout.profile === name) u.push('排版')
  if (ai.layout.fallback_profile === name) u.push('排版兜底')
  ui.value.rules.forEach(r => { if (r.ai_review.profile === name) u.push('规则「' + r.name + '」') })
  return u
}
