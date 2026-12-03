"""淘宝领券落地页（可选，convert.taobao.landing）：把转链拿到的商品和券信息交给自己的 Cloudflare Worker，
换回一个短链接（https://你的域名/s/xxxxxx）。Worker 代码和部署步骤在 tools/landing/。

生成失败不影响发送：返回 None，消息照常只发淘口令。"""

import time

from ..log import log

_cache = {}            # 淘口令 → (短链接, 生成时间)；同一个口令一天内不重复生成（Worker 免费版 KV 每天限写 1000 次）
CACHE_SECONDS = 20 * 3600
CACHE_MAX = 2000


def landing_ready(s):
    lp = s.convert.taobao.landing
    return lp.enabled and lp.base_url.startswith("https://") and bool(lp.api_token)


async def make_landing(http, s, page, ref=""):
    """page 是 taobao._page_data 的结果。返回短链接或 None。"""
    lp = s.convert.taobao.landing
    if not page or not page.get("token"):
        return None
    now = time.time()
    hit = _cache.get(page["token"])
    if hit and now - hit[1] < CACHE_SECONDS:
        return hit[0]
    base = lp.base_url.rstrip("/")
    try:
        resp = await http.post(f"{base}/api/new", json=page, timeout=8,
                               headers={"Authorization": f"Bearer {lp.api_token}"})
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code != 200 or not data.get("id"):
            log(f"{ref} 领券落地页生成失败 HTTP {resp.status_code} {str(data or resp.text)[:120]}，照常发淘口令")
            return None
    except Exception as e:  # noqa: BLE001
        log(f"{ref} 领券落地页生成失败（{type(e).__name__}: {e}），照常发淘口令")
        return None
    url = f"{base}/s/{data['id']}"
    if len(_cache) >= CACHE_MAX:
        _cache.clear()
    _cache[page["token"]] = (url, now)
    return url


async def apply_landing(http, s, conv, ref=""):
    """转链结果里有淘宝落地页数据时，把消息里的链接换成落地页短链接。换成了返回 True。"""
    if not (conv.page and landing_ready(s)):
        return False
    url = await make_landing(http, s, conv.page, ref)
    if not url:
        return False
    conv.url, conv.drop_link, conv.landing = url, False, True
    if not s.convert.taobao.landing.keep_tpwd:
        conv.extra = None
    log(f"{ref} 领券落地页: {url}")
    return True
