"""京东转链（折淘客 → 京东联盟）。"""

import json
import re

from .ztk import ConvertFail, brief, ztk_get


def jd_candidates(link):
    """线报正文里的京东短链常粘着价格文字（如 …mOQLwWQ9.89元），生成几个候选逐个试。"""
    cands = [link]
    m = re.match(r"(https?://u\.jd\.com/)([A-Za-z0-9.\-]+)", link)
    if m:
        base, seg = m.group(1), m.group(2)
        for cand in (
            seg.split(".")[0].rstrip("0123456789"),
            re.sub(r"-\d+$", "", seg).rstrip("0123456789"),
            seg.rstrip("0123456789"),
            # 短码一般 7 位（少数 8 位）；正文没换行时会粘上下一行的英文（mazjpJo + pidan → mazjpJopidan）
            seg[:7] if len(seg) > 8 else "",
            seg[:8] if len(seg) > 8 else "",
        ):
            if cand and base + cand not in cands:
                cands.append(base + cand)
    return cands[:4]


async def convert_jd(http, s, link):
    """返回 (推广短链, 商品主图, 京口令, 佣金 {"rate", "fee"})；signurl=5 一次调用同时拿到。
    几个候选都没转成抛 ConvertFail，接口不通抛 RuntimeError。"""
    data = None
    for cand in jd_candidates(link):
        data = await ztk_get(
            http,
            "/api/open_jing_union_open_promotion_byunionid_get.ashx",
            {
                "appkey": s.convert.zhetaoke.appkey,
                "materialId": cand,
                "unionId": s.convert.jd.union_id,
                "chainType": 2,
                "signurl": 5,
            },
        )
        content = data.get("content") or []
        if content:
            c = content[0]
            if c.get("shorturl"):
                # 佣金：tkrate3 = 比例 %，tkfee3 = 按券后价算的每单佣金（元）。只在管理台显示
                comm = {"rate": str(c.get("tkrate3") or ""), "fee": str(c.get("tkfee3") or "")}
                return c["shorturl"], c.get("pict_url"), (c.get("tkl") or "").strip() or None, comm
        inner = (data.get("jd_union_open_promotion_byunionid_get_response") or {}).get("result")
        if isinstance(inner, str):
            inner = json.loads(inner)
        short = ((inner or {}).get("data") or {}).get("shortURL")
        if short:
            return short, None, None, {}   # 优惠券这类链接只给短链，没有商品和佣金
    raise ConvertFail(f"京东联盟没返回推广链接 {brief(data, s, 150)}")
