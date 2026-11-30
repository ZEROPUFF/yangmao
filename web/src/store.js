// 全页面共用的状态：配置（正在编辑的那份）、运行状态、提示。各页面直接 import 使用。
import { computed, reactive, ref } from 'vue'
import { api } from './lib/api.js'
import { fromUI, toUI } from './lib/settings.js'

export const ui = ref(null)                 // 正在编辑的配置（页面结构）
export const defaults = reactive({
  review_prompt: '', layout_prompt: '', normalize_map: {}, obfuscate_map: {}, noise_patterns: [],
  aff_params: [], aff_url_patterns: [], aff_text_patterns: [],
})
export const warnings = ref([])             // 后端给的配置提醒
export const saveErrors = ref([])
export const saving = ref(false)
export const st = reactive({                // /api/status
  ws_online: false, group_openid_set: false, counters: {}, recent: [], categories: [], outcome_labels: {},
  cursors: {}, now: Date.now() / 1000, started_at: 0, last_poll_at: 0, fetched: 0, seen_id: 0, app_id: '', last_error: '',
})

let saved = null
const baseline = ref('')
export const dirty = computed(() => !!ui.value && JSON.stringify(fromUI(ui.value)) !== baseline.value)

// ---- 提示 ----
export const toastMsg = ref('')
let toastTimer = null
export function toast(msg) {
  toastMsg.value = msg
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toastMsg.value = '' }, 2400)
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

export function resetUI() {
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
    const open = new Set(ui.value.rules.filter(r => r._open).map(r => r.name))
    apply(data.settings, data.warnings)
    ui.value.rules.forEach(r => { r._open = open.has(r.name) })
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
  if (ui.value.ai_review.profile === name) u.push('审核默认')
  if (ui.value.ai_layout.profile === name) u.push('排版')
  ui.value.rules.forEach(r => { if (r.ai_review.profile === name) u.push('规则「' + r.name + '」') })
  return u
}
