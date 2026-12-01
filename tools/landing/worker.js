// 领券落地页 + 短链接（Cloudflare Worker，免费版就够用）。部署步骤见同目录 README.md。
//
// 绑定：
//   LINKS  KV 命名空间，存每个短链接对应的商品和券信息（到券结束后一天自动删除）
//   TOKEN  机密变量（Secret），和转发器「领券落地页 › 密钥」一样
//
// 接口：
//   POST /api/new   Authorization: Bearer <TOKEN>，body 是商品和券信息（JSON），返回 {"id": "xxxxxxx"}
//   GET  /s/<id>    领券页：券面额、券后价、倒计时、一键复制淘口令、直接打开淘宝

const FIELDS = {
  title: 120, img_url: 500, origin_price: 16, price: 16, coupon: 16, coupon_info: 60,
  coupon_start_time: 25, coupon_end_time: 25, shop: 60, token: 80, url: 1500, tb_short: 200,
}
const TB_SHORT_RE = /^https:\/\/(s|m)\.tb\.cn\/h\.[A-Za-z0-9]+$/
const ID_RE = /^[A-Za-z0-9]{7}$/
const TB_HOST_RE = /(^|\.)(taobao\.com|tmall\.com|tb\.cn)$/i
const DAY = 86400

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    try {
      if (url.pathname === '/api/new' && request.method === 'POST') return await create(request, env)
      const m = url.pathname.match(/^\/s\/([^/]+)\/?$/)
      if (m && request.method === 'GET') return await show(m[1], env)
      return new Response('not found', { status: 404 })
    } catch (e) {
      return json({ error: String(e && e.message || e) }, 500)
    }
  },
}

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json; charset=utf-8' } })
}

function sameText(a, b) {
  // 逐字比较，不因为前几位对上就提前返回
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false
  let diff = 0
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i)
  return diff === 0
}

function httpsUrl(v, onlyTaobao) {
  try {
    const u = new URL(v)
    if (u.protocol !== 'https:') return ''
    if (onlyTaobao && !TB_HOST_RE.test(u.hostname)) return ''
    return u.toString()
  } catch { return '' }
}

// 折淘客给的时间是北京时间「2026-12-31 23:59:59」
function cnTime(v) {
  const t = Date.parse(String(v || '').trim().replace(' ', 'T') + '+08:00')
  return isNaN(t) ? null : t
}

function newId() {
  const abc = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
  const bytes = crypto.getRandomValues(new Uint8Array(7))
  return Array.from(bytes, b => abc[b % abc.length]).join('')
}

async function create(request, env) {
  if (!env.TOKEN || !env.LINKS) return json({ error: 'Worker 没绑定 LINKS 或没设置 TOKEN' }, 501)
  const auth = request.headers.get('authorization') || ''
  if (!sameText(auth, 'Bearer ' + env.TOKEN)) return json({ error: 'unauthorized' }, 401)
  let body
  try { body = await request.json() } catch { return json({ error: 'body 不是 JSON' }, 400) }
  const data = {}
  for (const [k, max] of Object.entries(FIELDS)) data[k] = String(body[k] ?? '').trim().slice(0, max)
  data.img_url = httpsUrl(data.img_url, false)
  data.url = httpsUrl(data.url, true)
  if (!TB_SHORT_RE.test(data.tb_short)) data.tb_short = ''
  if (!data.token && !data.url) return json({ error: '没有淘口令也没有链接' }, 400)
  // 存到券结束后一天，最少 2 天、最多 31 天
  const end = cnTime(data.coupon_end_time)
  let ttl = end ? Math.floor((end - Date.now()) / 1000) + DAY : 7 * DAY
  ttl = Math.min(31 * DAY, Math.max(2 * DAY, ttl))
  let id = newId()
  for (let i = 0; i < 3 && await env.LINKS.get('s:' + id); i++) id = newId()
  await env.LINKS.put('s:' + id, JSON.stringify(data), { expirationTtl: ttl })
  return json({ id })
}

async function show(id, env) {
  const headers = {
    'content-type': 'text/html; charset=utf-8',
    'cache-control': 'public, max-age=300',
    'x-robots-tag': 'noindex',
    'referrer-policy': 'no-referrer',
    'content-security-policy': "default-src 'none'; img-src https: data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'",
  }
  const raw = ID_RE.test(id) && env.LINKS ? await env.LINKS.get('s:' + id) : null
  if (!raw) return new Response(GONE_HTML, { status: 404, headers })
  // 数据放进 <script type="application/json">，把 < 转义掉，标题里写什么都不会变成标签
  const safe = raw.replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029')
  return new Response(PAGE_HTML.replace('__DATA__', () => safe), { headers })
}

const GONE_HTML = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>链接已过期</title><style>body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#f3f3f5;color:#4b5563;
display:flex;align-items:center;justify-content:center;min-height:90vh;margin:0;text-align:center;padding:20px}</style></head>
<body><div><div style="font-size:42px">🎫</div><p>这个领券链接已过期或不存在<br>回群里看看最新的线报吧</p></div></body></html>`

const PAGE_HTML = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="color-scheme" content="light dark" />
<link rel="icon" href="data:," />
<title>领券</title>
<style>
:root{color-scheme:light dark;--page-bg:#f3f3f5;--card-bg:#fff;--ink:#1f2329;--ink-2:#4b5563;--ink-3:#8a919c;--line:#ececf0;
--red:#f23030;--red-soft:#fff1f0;--amber:#b25f00;--shadow:0 6px 24px rgba(31,35,41,.08);--radius:14px}
@media (prefers-color-scheme:dark){:root{--page-bg:#16181c;--card-bg:#22252b;--ink:#f2f3f5;--ink-2:#c3c9d1;--line:#33373f;--red-soft:#3a2323;--shadow:0 6px 24px rgba(0,0,0,.35)}}
*{box-sizing:border-box}html,body{margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans SC",sans-serif;background:var(--page-bg);
color:var(--ink);-webkit-font-smoothing:antialiased;padding-bottom:calc(150px + env(safe-area-inset-bottom))}
button{min-height:44px;font-family:inherit;cursor:pointer}
.wrap{max-width:560px;margin:0 auto;padding:14px 12px 8px}
.ticket{position:relative;border-radius:var(--radius);background:linear-gradient(100deg,#ff8a3d 0%,#fb4d2e 48%,#f5222d 100%);color:#fff;padding:20px 20px 18px;box-shadow:var(--shadow);overflow:hidden}
.ticket::before,.ticket::after{content:"";position:absolute;top:50%;width:22px;height:22px;border-radius:50%;background:var(--page-bg);transform:translateY(-50%)}
.ticket::before{left:-11px}.ticket::after{right:-11px}
.ticket-main{display:flex;align-items:center;gap:14px}
.ticket-info{flex:1 1 auto;min-width:0}
.ticket-name{font-size:21px;font-weight:700;line-height:1.25}
.ticket-time{margin-top:5px;font-size:12px;opacity:.92;line-height:1.5}
.ticket-amount{flex:0 0 auto;text-align:right;line-height:1}
.ticket-amount .yen{font-size:20px;font-weight:600;vertical-align:14px}
.ticket-amount .num{font-size:46px;font-weight:800;letter-spacing:-1px;font-variant-numeric:tabular-nums}
.ticket-divider{border-top:1.5px dashed rgba(255,255,255,.45);margin:14px 2px 12px}
.ticket-foot{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.ticket-status{font-size:13px;font-weight:600;display:flex;align-items:center;gap:6px}
.dot{width:8px;height:8px;border-radius:50%;background:#7dff9a;box-shadow:0 0 0 3px rgba(125,255,154,.25)}
.countdown{display:flex;align-items:center;gap:5px;font-size:13px}
.cd-box{background:rgba(0,0,0,.28);border-radius:6px;padding:3px 7px;font-weight:700;font-variant-numeric:tabular-nums;min-width:34px;text-align:center}
.ticket.expired{background:linear-gradient(100deg,#9aa0a8,#6b7280)}.ticket.expired .dot{background:#e5e7eb;box-shadow:none}
.card{background:var(--card-bg);border-radius:var(--radius);box-shadow:var(--shadow);margin-top:12px;overflow:hidden}
.product-img{position:relative;background:#fff}
.product-img img{display:block;width:100%;aspect-ratio:1/1;object-fit:cover}
.save-badge{position:absolute;left:12px;bottom:12px;background:var(--red);color:#fff;font-size:13px;font-weight:700;padding:6px 12px;border-radius:999px}
.product-body{padding:16px 16px 18px}
.product-title{font-size:17px;font-weight:600;line-height:1.55;margin:0}
.shop{font-size:12.5px;color:var(--ink-3);margin-top:4px}
.price-row{display:flex;align-items:baseline;flex-wrap:wrap;gap:6px 12px;margin-top:14px}
.price-label{font-size:15px;color:var(--red);font-weight:600}
.price-final{color:var(--red);font-weight:800;line-height:1}
.price-final .yen{font-size:20px}.price-final .num{font-size:38px;font-variant-numeric:tabular-nums}
.price-origin{color:var(--ink-3);font-size:15px}
.breakdown{margin-top:14px;background:var(--red-soft);border-radius:10px;padding:10px 12px;font-size:13.5px;color:var(--ink-2);text-align:center;font-variant-numeric:tabular-nums}
.steps{padding:16px 16px 18px}.steps h2{font-size:16px;margin:0 0 14px}
.step{display:flex;gap:12px;padding:9px 0}.step+.step{border-top:1px solid var(--line)}
.step-num{flex:0 0 auto;width:26px;height:26px;border-radius:50%;background:var(--red);color:#fff;font-size:14px;font-weight:700;display:flex;align-items:center;justify-content:center}
.step.done .step-num{background:#1db954}
.step-text{font-size:14.5px;line-height:1.6;color:var(--ink-2)}.step-text b{color:var(--ink)}
.warn{margin-top:12px;font-size:13px;color:var(--amber);background:rgba(255,170,0,.1);border-radius:8px;padding:9px 12px;line-height:1.6}
.token-card{padding:16px}.token-card h2{font-size:16px;margin:0 0 6px}
.token-hint{font-size:13px;color:var(--ink-3);margin:0 0 12px}
.token-box{border:1.5px dashed #f5a3a3;background:var(--red-soft);border-radius:10px;padding:13px 14px;font-size:14px;line-height:1.7;color:var(--ink);word-break:break-all;width:100%;text-align:left}
.fineprint{font-size:12px;color:var(--ink-3);line-height:1.7;padding:14px 6px 4px}
.cta-bar{position:fixed;left:0;right:0;bottom:0;z-index:20;padding:10px 12px calc(10px + env(safe-area-inset-bottom));
background:color-mix(in srgb,var(--page-bg) 82%,transparent);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px)}
.cta-inner{max-width:560px;margin:0 auto}
.cta-btn{width:100%;border:0;border-radius:999px;padding:15px 20px;background:linear-gradient(180deg,#ffd76e 0%,#ffb52e 55%,#ff9d2e 100%);
color:#c4000f;font-size:19px;font-weight:800;letter-spacing:1px;box-shadow:0 8px 20px rgba(255,157,46,.4)}
.cta-btn.copied{background:linear-gradient(180deg,#4ade80,#22c55e);color:#fff}
.cta-btn:disabled{background:#c9ccd1;color:#6b7280;box-shadow:none}
.open-btn{display:block;text-align:center;margin-top:8px;padding:11px;border-radius:999px;border:1.5px solid var(--red);color:var(--red);font-weight:700;text-decoration:none;font-size:15px}
.cta-sub{text-align:center;font-size:12px;color:var(--ink-3);margin-top:7px}
.toast{position:fixed;left:50%;top:18px;transform:translate(-50%,-16px);background:rgba(20,22,26,.92);color:#fff;font-size:14px;font-weight:600;
padding:11px 18px;border-radius:999px;z-index:50;opacity:0;pointer-events:none;transition:opacity .25s,transform .25s;max-width:calc(100vw - 32px);text-align:center}
.toast.show{opacity:1;transform:translate(-50%,0)}
.hide{display:none!important}
</style>
</head>
<body>
<main class="wrap">
  <section class="ticket" id="ticket">
    <div class="ticket-main">
      <div class="ticket-info">
        <div class="ticket-name" id="ticketName">商品优惠券</div>
        <div class="ticket-time" id="ticketTime"></div>
      </div>
      <div class="ticket-amount" id="ticketAmount"><span class="yen">¥</span><span class="num" id="couponAmount"></span></div>
    </div>
    <div class="ticket-divider"></div>
    <div class="ticket-foot">
      <div class="ticket-status"><span class="dot"></span><span id="statusText">优惠进行中</span></div>
      <div class="countdown" id="countdown">
        <span id="cdLabel">距结束</span>
        <span class="cd-box" id="cdD">0天</span><span class="cd-box" id="cdH">00</span>:<span class="cd-box" id="cdM">00</span>:<span class="cd-box" id="cdS">00</span>
      </div>
    </div>
  </section>

  <section class="card">
    <div class="product-img" id="imgWrap">
      <img id="productImg" alt="" />
      <span class="save-badge hide" id="saveBadge"></span>
    </div>
    <div class="product-body">
      <h1 class="product-title" id="productTitle"></h1>
      <div class="shop" id="shop"></div>
      <div class="price-row" id="priceRow">
        <span class="price-label">券后到手</span>
        <span class="price-final"><span class="yen">¥</span><span class="num" id="priceFinal"></span></span>
        <span class="price-origin" id="priceOriginWrap">现价 <s>¥<span id="priceOrigin"></span></s></span>
      </div>
      <div class="breakdown" id="breakdown"></div>
    </div>
  </section>

  <section class="card steps">
    <h2>领券只要 2 步</h2>
    <div class="step" id="step1"><div class="step-num">1</div><div class="step-text">点下面的按钮<b>复制口令</b>（点口令框也能复制）</div></div>
    <div class="step"><div class="step-num">2</div><div class="step-text">打开<b>「淘宝」</b>App，会自动弹出领券窗口，领了再下单就是券后价</div></div>
    <div class="warn">领券后要在优惠券有效期内下单，过期就恢复原价了。</div>
  </section>

  <section class="card token-card" id="tokenCard">
    <h2>淘口令</h2>
    <p class="token-hint">点一下口令框就能复制，打开淘宝自动跳转领券。</p>
    <button type="button" class="token-box" id="tokenBox"></button>
  </section>

  <p class="fineprint">价格和优惠以淘宝下单页为准；优惠券数量有限，先到先得。</p>
</main>

<div class="cta-bar">
  <div class="cta-inner">
    <button type="button" class="cta-btn" id="ctaBtn">复制口令，打开淘宝领券</button>
    <a class="open-btn hide" id="openBtn" rel="noreferrer">直接打开淘宝领券</a>
    <div class="cta-sub" id="ctaSub"></div>
  </div>
</div>
<div class="toast" id="toast" role="status"></div>

<script type="application/json" id="data">__DATA__</script>
<script>
(function () {
  var d = JSON.parse(document.getElementById('data').textContent)
  function $(id) { return document.getElementById(id) }
  function num(v) { var n = parseFloat(v); return isNaN(n) ? null : n }
  function money(v) { var n = num(v); return n === null ? '' : String(+n.toFixed(2)) }
  function pad(n) { return (n < 10 ? '0' : '') + n }
  function cnTime(v) { var t = Date.parse(String(v || '').trim().replace(' ', 'T') + '+08:00'); return isNaN(t) ? null : t }

  var price = num(d.price), origin = num(d.origin_price), coupon = num(d.coupon)
  var save = origin !== null && price !== null && origin > price ? origin - price : coupon

  document.title = '领券 · ' + d.title
  $('productTitle').textContent = d.title
  $('shop').textContent = d.shop || ''
  if (d.img_url) { $('productImg').src = d.img_url; $('productImg').alt = d.title; $('productImg').onerror = function () { $('imgWrap').classList.add('hide') } }
  else $('imgWrap').classList.add('hide')
  if (coupon) { $('couponAmount').textContent = money(coupon); $('ticketName').textContent = d.coupon_info || '商品优惠券' }
  else { $('ticketAmount').classList.add('hide'); $('ticketName').textContent = '专属优惠链接' }
  if (save) { $('saveBadge').textContent = '立省 ¥' + money(save); $('saveBadge').classList.remove('hide') }
  if (price !== null) $('priceFinal').textContent = money(price); else $('priceRow').classList.add('hide')
  if (origin !== null && origin !== price) $('priceOrigin').textContent = money(origin); else $('priceOriginWrap').classList.add('hide')
  if (origin !== null && price !== null && coupon) $('breakdown').textContent = '现价 ¥' + money(origin) + ' − 优惠券 ¥' + money(coupon) + ' = 到手 ¥' + money(price)
  else $('breakdown').classList.add('hide')
  $('ticketTime').textContent = d.coupon_start_time || d.coupon_end_time ? '有效期 ' + (d.coupon_start_time || '').slice(0, 10) + ' ~ ' + (d.coupon_end_time || '').slice(0, 16) : ''
  $('ctaSub').textContent = (price !== null ? '券后 ¥' + money(price) : '') + (d.coupon_end_time ? ' · ' + d.coupon_end_time.slice(5, 16) + ' 结束' : '')

  var tokenText = d.token ? d.token + ' ' + d.title : ''
  if (tokenText) $('tokenBox').textContent = tokenText
  else { $('tokenCard').classList.add('hide'); $('ctaBtn').classList.add('hide') }
  var isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent || '')
  var openUrl = d.tb_short || d.url
  if (openUrl) { $('openBtn').href = openUrl; $('openBtn').classList.remove('hide') }

  var startT = cnTime(d.coupon_start_time), endT = cnTime(d.coupon_end_time), expired = false
  if (endT === null) $('countdown').classList.add('hide')
  function tick() {
    var now = Date.now(), target = endT
    if (startT !== null && now < startT) { target = startT; $('cdLabel').textContent = '距开始'; $('statusText').textContent = '优惠即将开始' }
    else if (endT !== null && now > endT) {
      expired = true
      $('ticket').classList.add('expired'); $('statusText').textContent = '优惠券已过期'; $('countdown').classList.add('hide')
      $('ctaBtn').disabled = true; $('ctaBtn').textContent = '优惠券已过期'
      return
    }
    if (target === null) return
    var s = Math.max(0, Math.floor((target - now) / 1000))
    $('cdD').textContent = Math.floor(s / 86400) + '天'
    $('cdH').textContent = pad(Math.floor(s % 86400 / 3600))
    $('cdM').textContent = pad(Math.floor(s % 3600 / 60))
    $('cdS').textContent = pad(s % 60)
  }
  tick(); setInterval(tick, 1000)

  var timer = null
  function toast(msg) { var t = $('toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(timer); timer = setTimeout(function () { t.classList.remove('show') }, 2600) }
  function fallbackCopy(text) {
    var ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'
    document.body.appendChild(ta); ta.select(); var ok = false
    try { ok = document.execCommand('copy') } catch (e) { ok = false }
    document.body.removeChild(ta); return ok
  }
  function done() {
    $('step1').classList.add('done'); $('step1').querySelector('.step-num').textContent = '✓'
    $('ctaBtn').classList.add('copied'); $('ctaBtn').textContent = '✓ 已复制，去打开淘宝'
    setTimeout(function () { if (!expired) { $('ctaBtn').classList.remove('copied'); $('ctaBtn').textContent = '复制口令，打开淘宝领券' } }, 6000)
    toast('口令已复制，打开淘宝就能领券')
    // iPhone：s.tb.cn 短链是淘宝的通用链接，打开会直接拉起淘宝 App（微信 / QQ 会先问一句「打开第三方应用」）
    if (isIOS && d.tb_short) setTimeout(function () { location.href = d.tb_short }, 500)
  }
  function copy() {
    if (expired) { toast('优惠券已过期啦'); return }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(tokenText).then(done, function () { fallbackCopy(tokenText) ? done() : toast('复制失败，请长按口令手动复制') })
    } else if (fallbackCopy(tokenText)) done()
    else toast('复制失败，请长按口令手动复制')
  }
  $('ctaBtn').addEventListener('click', copy)
  $('tokenBox').addEventListener('click', copy)
})()
</script>
</body>
</html>`
