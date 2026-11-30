// 调后端接口。返回 { status, data }，网络错误时 status 为 0。
export async function api(method, url, body) {
  try {
    const r = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    let data = {}
    try { data = await r.json() } catch { /* 非 JSON 响应 */ }
    return { status: r.status, data }
  } catch (e) {
    return { status: 0, data: { ok: false, error: '连不上转发程序：' + e.message } }
  }
}
