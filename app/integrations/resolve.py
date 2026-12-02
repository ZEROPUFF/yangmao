"""第三方中转链接（1.mlj94.com、各种淘客落地页短链……）还原成能转链的东西。

很多线报用自己的短链包一层：点开 302 到一个落地页，网址参数里带着淘宝的 s.tb.cn 短码（tkey）、
淘口令（token / tk）或商品 ID（item_id）。这里跟一下跳转、从参数里取出来，交给后面的转链换成自己的：
  - 跳转后就是京东 / 淘宝 / 拼多多网址 → 直接用；
  - 参数里有 tkey → https://s.tb.cn/h.{tkey}；
  - 参数里有淘口令 → 口令原文（后面按原帖口令换成自己的）；
  - 都没有 → None（这条链接会当成别人的推广去掉）。
只读跳转地址，不下载页面正文，一般零点几秒。结果缓存在内存里。
"""

import re
from urllib.parse import parse_qs, urlsplit

from .convert import platform_of

UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"}
_TKL_RE = re.compile(r"[￥¥$€₤₳฿₴][A-Za-z0-9]{8,14}[￥¥$€₤₳฿₴)]|[A-Za-z0-9]{8,14}\)/")
_cache = {}
CACHE_MAX = 3000


def _norm_tkl(v):
    """「3฿WR006R7Y9n6)/ CA66」这类新写法的口令统一成「￥WR006R7Y9n6￥」，后面的口令识别、解析才认得。"""
    m = re.search(r"[A-Za-z0-9]{10,13}", re.sub(r"^\d(?=[^\dA-Za-z])", "", v.strip()))
    return f"￥{m.group(0)}￥" if m else None


def _from_query(url):
    q = {k.lower(): v[0] for k, v in parse_qs(urlsplit(url).query).items() if v}
    tkey = q.get("tkey") or q.get("tb_key")
    if tkey and re.fullmatch(r"[A-Za-z0-9]{5,12}", tkey):
        return f"https://s.tb.cn/h.{tkey}"
    for k in ("token", "tk", "tkl", "kouling", "tpwd"):
        v = (q.get(k) or "").strip()
        if v and _TKL_RE.search(v):
            return _norm_tkl(v)
    return None


async def resolve(http, url, hops=3):
    """返回还原出来的京东 / 淘宝 / 拼多多网址或淘口令；还原不出返回 None。"""
    if url in _cache:
        return _cache[url]
    found, cur = None, url
    try:
        for _ in range(hops):
            r = await http.get(cur, headers=UA, timeout=6, follow_redirects=False)
            loc = r.headers.get("location")
            if not loc:
                break
            cur = str(r.url.join(loc))
            if platform_of(cur):
                found = cur
                break
            found = _from_query(cur)
            if found:
                break
        else:
            found = found or _from_query(cur)
        if not found and cur != url:
            found = _from_query(cur)
    except Exception:  # noqa: BLE001  打不开就当还原不出
        found = None
    if len(_cache) >= CACHE_MAX:
        _cache.clear()
    _cache[url] = found
    return found
