// 显示用的小工具。now 是服务器时间（秒），用它算「几分钟前」，不受本机时钟影响。

export function ago(t, now) {
  if (!t) return '—'
  const d = Math.max(0, (now || Date.now() / 1000) - t)
  if (d < 60) return Math.floor(d) + ' 秒前'
  if (d < 3600) return Math.floor(d / 60) + ' 分钟前'
  if (d < 86400) return Math.floor(d / 3600) + ' 小时前'
  return Math.floor(d / 86400) + ' 天前'
}

export function duration(d) {
  if (!d || d < 0) return '—'
  const h = Math.floor(d / 3600), m = Math.floor(d % 3600 / 60)
  return h ? h + ' 小时 ' + m + ' 分' : m + ' 分钟'
}

export const fmtTime = (t) => t ? new Date(t * 1000).toLocaleString() : '—'

// 日志里的原因带了「线报 xxx#123」前缀，列表里已经有标题了，去掉
export const shortReason = (s) => String(s || '').replace(/^线报 \S+?#\d+\s*/, '').replace(/^「[^」]*」/, '')

export const codeCls = (c) =>
  c === 'sent' || c === 'queued' ? 'ok'
    : ['ai_reject', 'duplicate'].includes(c) ? 'warn'
      : ['no_target', 'send_failed', 'ai_error'].includes(c) ? 'bad' : ''

// 处理结果 → Element Plus 标签颜色
export const codeType = (c) => ({ ok: 'success', warn: 'warning', bad: 'danger' })[codeCls(c)] || 'info'

export const randomKey = () => 'xbk-' + Math.random().toString(36).slice(2, 10) + Math.random().toString(36).slice(2, 6)
