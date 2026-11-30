"""淘宝转链（折淘客高佣转链）和商品图兜底。"""

import re

from ..log import log
from .ztk import fetch_mobile_page, ztk_get


async def tb_extract_long_link(http, link):
    """m.tb.cn 落地页正文里藏着原帖的 s.click 长链接，扒出来（解析接口吃这个）。"""
    try:
        body = await fetch_mobile_page(http, link)
        m = re.search(r"https://s\.click\.taobao\.com/t\?[^\"\'\s<>]+", body) or re.search(
            r"https://uland\.taobao\.com/coupon/edetail\?[^\"\'\s<>]+", body
        )
        if m:
            return m.group(0).replace("&amp;", "&")
    except Exception:
        pass
    return None


async def convert_tb(http, s, link):
    """淘宝转链：先解析商品编号拿到字符串ID，再高佣转链。返回 (推广链接, 淘口令, 商品图)。
    解析顺序：短链落地页里的 s.click 长链接（最稳）→ 短链本身。"""
    if "m.tb.cn" in link:
        link = link.rstrip("=")  # 原帖里短链尾巴常粘连 === 之类的脏字符
    base = {"appkey": s.convert.zhetaoke.appkey, "sid": s.convert.taobao.sid, "pid": s.convert.taobao.pid}
    link_candidates = [link]
    m = re.match(r"(https?://(?:m|s)\.tb\.cn/h\.)([A-Za-z0-9]+)", link)
    if m and len(m.group(2)) > 7:
        link_candidates.append(m.group(1) + m.group(2)[:7])  # 正文数字常粘在短码尾巴上
    contents = []
    for cand in link_candidates:
        long_link = await tb_extract_long_link(http, cand)
        if long_link:
            contents.append(long_link)
    contents.extend(link_candidates)
    item_id = None
    for content in contents:
        try:
            d1 = await ztk_get(http, "/api/open_shangpin_id.ashx", {**base, "content": content, "type": 1})
        except Exception as e:
            log(f"淘宝解析接口不可达: {e}")
            return None, None, None
        if isinstance(d1, dict) and d1.get("item_id"):
            item_id = d1["item_id"]
            break
        log(f"淘宝解析未成功: {str(d1)[:150]}")
    if not item_id:
        return None, None, None
    try:
        d2 = await ztk_get(http, "/api/open_gaoyongzhuanlian.ashx", {**base, "num_iid": item_id, "signurl": 5})
    except Exception as e:
        log(f"淘宝转链接口不可达: {e}")
        return None, None, None
    content = d2.get("content") or []
    if not content:
        log(f"淘宝转链未成功: {str(d2)[:180]}")
        return None, None, None
    c = content[0]
    new = c.get("coupon_click_url") or c.get("shorturl2") or c.get("shorturl") or c.get("item_url")
    return new, c.get("tkl"), c.get("pict_url")


async def tb_image(http, link):
    """淘宝商品图兜底：自己抓落地页找 og:image，失败返回 None（不影响发送）。"""
    try:
        body = await fetch_mobile_page(http, link)
        m = re.search(r'property="og:image"\s+content="([^"]+)"', body)
        if m:
            url = m.group(1)
            return "https:" + url if url.startswith("//") else url
        m = re.search(r"https?://img\.alicdn\.com/[^\"\s']+\.(?:jpg|png|webp)", body)
        if m:
            return m.group(0)
    except Exception:
        pass
    return None
