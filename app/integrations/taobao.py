"""淘宝转链（折淘客高佣转链）和商品图兜底。"""

import re

from .ztk import ConvertFail, brief, fetch_mobile_page, ztk_get


async def tb_extract_long_link(http, link):
    """m.tb.cn 落地页正文里藏着原帖的 s.click 长链接，扒出来（解析接口吃这个）。
    返回 (长链接, 没取到的原因)。"""
    try:
        body = await fetch_mobile_page(http, link)
    except Exception as e:  # noqa: BLE001
        return None, f"打不开落地页（{type(e).__name__}）"
    m = re.search(r"https://s\.click\.taobao\.com/t\?[^\"\'\s<>]+", body) or re.search(
        r"https://uland\.taobao\.com/coupon/edetail\?[^\"\'\s<>]+", body
    )
    if m:
        return m.group(0).replace("&amp;", "&"), ""
    return None, "落地页里没有长链接"


async def convert_tb(http, s, link):
    """淘宝转链：先解析商品编号拿到字符串ID，再高佣转链。返回 (推广链接, 淘口令, 商品图, 落地页数据)。
    解析顺序：短链落地页里的 s.click 长链接（最稳）→ 短链本身。
    没转成抛 ConvertFail（原因里写清楚每一步），接口不通抛 RuntimeError。"""
    if "m.tb.cn" in link:
        link = link.rstrip("=")  # 原帖里短链尾巴常粘连 === 之类的脏字符
    base = {"appkey": s.convert.zhetaoke.appkey, "sid": s.convert.taobao.sid, "pid": s.convert.taobao.pid}
    link_candidates = [link]
    m = re.match(r"(https?://(?:m|s)\.tb\.cn/h\.)([A-Za-z0-9]+)", link)
    if m and len(m.group(2)) > 7:
        link_candidates.append(m.group(1) + m.group(2)[:7])  # 正文数字常粘在短码尾巴上
    contents, notes = [], []
    for cand in link_candidates:
        if not cand.startswith("http"):
            continue   # 原帖淘口令：直接交给解析接口
        long_link, why = await tb_extract_long_link(http, cand)
        if long_link:
            contents.append(long_link)
        else:
            notes.append(f"{cand} {why}")
    contents.extend(link_candidates)
    item_id = None
    for content in contents:
        d1 = await ztk_get(http, "/api/open_shangpin_id.ashx", {**base, "content": content, "type": 1})
        if isinstance(d1, dict) and d1.get("item_id"):
            item_id = d1["item_id"]
            break
        label = "长链接" if content not in link_candidates else content
        notes.append(f"解析 {label} 未成功 {brief(d1, s, 100)}")
    if not item_id:
        raise ConvertFail("解析不出商品：" + "；".join(notes))
    d2 = await ztk_get(http, "/api/open_gaoyongzhuanlian.ashx", {**base, "num_iid": item_id, "signurl": 5})
    content = d2.get("content") if isinstance(d2, dict) else None
    # 出错时 content 是一句话（例如 {'status': 301, 'content': '很抱歉！该商品已下架！'}），不是列表
    if not isinstance(content, list) or not content or not isinstance(content[0], dict):
        raise ConvertFail(f"高佣转链未成功 {brief(d2, s, 180)}")
    c = content[0]
    new = c.get("coupon_click_url") or c.get("shorturl2") or c.get("shorturl") or c.get("item_url")
    return new, c.get("tkl"), c.get("pict_url"), _page_data(c, new)


def _page_data(c, url):
    """高佣转链返回里领券落地页要用的几项（字段名见折淘客 open_gaoyongzhuanlian）。"""
    img = str(c.get("pict_url") or c.get("white_image") or "")
    if img.startswith("//"):
        img = "https:" + img
    return {
        "title": c.get("tao_title") or c.get("title") or "",
        "img_url": img,
        "origin_price": str(c.get("size") or ""),
        "price": str(c.get("quanhou_jiage") or ""),
        "coupon": str(c.get("coupon_info_money") or ""),
        "coupon_info": c.get("coupon_info") or "",
        "coupon_start_time": c.get("coupon_start_time") or "",
        "coupon_end_time": c.get("coupon_end_time") or "",
        "shop": c.get("shop_title") or c.get("nick") or "",
        "token": c.get("tkl") or "",
        "url": url or "",
        # 佣金（只在管理台看，不发到群里；Worker 不存这两项）
        "commission_rate": str(c.get("tkrate3") or ""),   # 佣金比例 %
        "commission_fee": str(c.get("tkfee3") or ""),     # 预估每单佣金（元），按券后价算
        # s.tb.cn 短链：iPhone 上打开会直接拉起淘宝 App（iOS 通用链接），落地页复制口令后自动打开它
        "tb_short": c.get("shorturl2") or "",
    }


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
