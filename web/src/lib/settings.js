// 后端配置 ⇄ 页面编辑用的结构。
// 页面专用字段都以 _ 开头（_id、_open、_kw…），提交前去掉；列表字段编辑时是文本，字典编辑时是行。

let _uid = 0
export const uid = () => 'u' + (++_uid)
const clone = (x) => JSON.parse(JSON.stringify(x))

export const splitList = (s) => String(s || '').split(/[,，、\n]+/).map(x => x.trim()).filter(Boolean)
export const joinList = (a) => (a || []).join('，')
const lines = (s) => String(s || '').split('\n').map(x => x.trim()).filter(Boolean)
export const mapRows = (m) => Object.entries(m || {}).map(([k, v]) => ({ k, v, _id: uid() }))

export function newRule() {
  return {
    _id: uid(), _open: true, _kw: '', _nkw: '', _price: '', _text: 'inherit',
    name: '新规则', enabled: true, label: '',
    match: { scope: 'title', any_keywords: [], none_keywords: [], sources: [], categories: [], exclude_categories: [], max_price: null },
    allow_text_only: null, ai_review: { enabled: false, profile: '', prompt: '' },
  }
}

export function newProfile(existing) {
  let name = 'new', i = 1
  while (existing.some(p => p.name === name)) name = 'new' + (++i)
  return { _id: uid(), name, _key_from: '', base_url: 'https://', model: '', api_key: '', api_key_set: false, timeout: 25, temperature: 0.3, _test: null, _busy: false }
}

export function toUI(s) {
  const u = clone(s)
  u.rules = s.rules.map(r => {
    const x = clone(r)
    x._id = uid()
    x._open = false
    x._kw = joinList(r.match.any_keywords)
    x._nkw = joinList(r.match.none_keywords)
    x._price = r.match.max_price == null ? '' : String(r.match.max_price)
    x._text = r.allow_text_only == null ? 'inherit' : (r.allow_text_only ? 'yes' : 'no')
    x.match.categories = x.match.categories || []
    x.match.exclude_categories = x.match.exclude_categories || []
    return x
  })
  u._profiles = Object.entries(s.ai.profiles || {}).map(([name, p]) => ({ ...clone(p), name, _key_from: name, _id: uid(), _test: null, _busy: false }))
  delete u.ai.profiles
  u.sources.items = (s.sources.items || []).map(x => ({ ...x, interval: x.interval == null ? '' : x.interval }))
  u._norm = mapRows(s.text_replace.normalize_map)
  u._obf = mapRows(s.text_replace.obfuscate_map)
  u._noise = (s.filter.noise.patterns || []).join('\n')
  u._affParams = (s.filter.aff.url_params || []).join('，')
  u._affUrl = (s.filter.aff.url_patterns || []).join('\n')
  u._affText = (s.filter.aff.text_patterns || []).join('\n')
  u._urgentCats = joinList(s.send.digest.urgent_categories)
  u._urgentKw = joinList(s.send.digest.urgent_keywords)
  u._allowDomains = (s.filter.own.allow_domains || []).join('\n')
  u._scenes = Object.entries(s.schedule.scenes || {}).map(([name, words]) => ({ _id: uid(), name, kw: joinList(words) }))
  delete u.schedule.scenes
  return u
}

export function fromUI(u) {
  const s = {}
  for (const [k, v] of Object.entries(u)) if (!k.startsWith('_')) s[k] = clone(v)
  s.rules = u.rules.map(r => {
    const x = {}
    for (const [k, v] of Object.entries(r)) if (!k.startsWith('_')) x[k] = clone(v)
    x.match.any_keywords = splitList(r._kw)
    x.match.none_keywords = splitList(r._nkw)
    x.match.max_price = r._price === '' || r._price == null ? null : Number(r._price)
    x.allow_text_only = r._text === 'inherit' ? null : r._text === 'yes'
    return x
  })
  s.ai.profiles = {}
  for (const p of u._profiles) {
    const x = {}
    for (const [k, v] of Object.entries(p)) if (!k.startsWith('_') && k !== 'name') x[k] = clone(v)
    x._key_from = p._key_from || ''
    s.ai.profiles[p.name.trim()] = x
  }
  s.sources.items = u.sources.items.map(x => ({ ...x, interval: x.interval === '' || x.interval == null ? null : Number(x.interval) }))
  s.text_replace.normalize_map = Object.fromEntries(u._norm.filter(r => r.k).map(r => [r.k, r.v]))
  s.text_replace.obfuscate_map = Object.fromEntries(u._obf.filter(r => r.k).map(r => [r.k, r.v]))
  s.filter.noise.patterns = lines(u._noise)
  s.filter.aff.url_params = splitList(u._affParams)
  s.filter.aff.url_patterns = lines(u._affUrl)
  s.filter.aff.text_patterns = lines(u._affText)
  s.send.digest.urgent_categories = splitList(u._urgentCats)
  s.send.digest.urgent_keywords = splitList(u._urgentKw)
  s.filter.own.allow_domains = lines(u._allowDomains)
  s.schedule.scenes = Object.fromEntries(u._scenes.filter(x => x.name.trim()).map(x => [x.name.trim(), splitList(x.kw)]))
  return s
}

// 保存失败时把字段路径翻成中文，例如 rules.0.match.scope → 规则 › 第1条 › 匹配条件 › scope
const FIELD_NAMES = {
  qq: 'QQ 机器人', server: '管理台', port: '端口', sources: '来源', items: '列表', poll_seconds: '拉取间隔',
  interval: '间隔', rules: '规则', match: '匹配条件', max_price: '价格上限', filter: '内容过滤',
  min_prose_chars: '单薄阈值', roundup_min_links: '合集链接数', aff: '邀请链接', noise: '正文清理', patterns: '规则',
  url_patterns: '链接正则', text_patterns: '正文正则', dedupe: '去重', window_hours: '时间窗口', similarity: '相似度',
  min_chars: '短标题字数', convert: '转链', max_links: '最多链接数', taobao: '淘宝', jd: '京东', pdd: '拼多多',
  link_mode: '发送形式', send: '发送', max_images: '最多配图数', md_image_width: '图片宽度',
  md_image_max_height: '图片最大高度', ai: 'AI', profiles: '接口', review: '审核', layout: '排版',
  timeout: '超时', temperature: '温度', retries: '重试次数', max_chars: '正文最多字数',
  wechat: '微信', digest_max: '汇总最多条数', webhook: '企业微信 webhook',
  schedule: '定时推送', slots: '时段', time: '时刻', days: '星期', links: '领券入口', refresh_at: '刷新时间', late_minutes: '补发时间',
  digest: '汇总', interval_minutes: '汇总间隔', max_lines: '最多列几条', keep_hours: '编号有效时间',
  storage: '数据保留', records_days: '处理记录保留天数', classify: '商品分类', ai_profile: 'AI 接口', whitelist: '大类白名单',
}

export function errorText(e) {
  const parts = String(e.loc || '').split('.').map(p => /^\d+$/.test(p) ? '第' + (Number(p) + 1) + '条' : (FIELD_NAMES[p] || p))
  return (parts.filter(Boolean).join(' › ') || '配置') + '：' + e.msg
}
