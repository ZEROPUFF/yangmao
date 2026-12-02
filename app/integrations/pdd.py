"""拼多多转链（走折淘客，但要用自己在拼多多开放平台建的应用凭证 + 多多进宝推广位 PID）。

PID 要先在多多进宝里关联应用、授权备案才能转链。拼多多联盟规定一个 PID 备案后只在一台机器上调用，
换机器要重新备案。"""

import re

from .ztk import ConvertFail, brief, ztk_get

PDD_HOST_RE = re.compile(r"(pinduoduo\.com|yangkeduo\.com)", re.I)


def pdd_ready(s):
    """折淘客 AppKey 和拼多多三项（App Key、App Secret、PID）都填了。"""
    p = s.convert.pdd
    return bool(s.convert.zhetaoke.appkey and p.app_key and p.app_secret and p.pid)


def _params(s, **extra):
    p = s.convert.pdd
    return {"appkey": s.convert.zhetaoke.appkey, "pdd_app_key": p.app_key, "pdd_app_secret": p.app_secret,
            "pid": p.pid, **extra}


async def convert_pdd(http, s, link):
    """拼多多转链：换成自己的推广短链；长链里带 goods_id，再查商品详情拿主图。
    返回 (推广短链, 商品图, 佣金 {"rate", "fee"})；没转成抛 ConvertFail，接口不通抛 RuntimeError。拼多多没有口令。"""
    data = await ztk_get(http, "/api/open_pdd_zhuanlian_new.ashx", _params(s, content=link))
    resp = (data.get("goods_zs_unit_generate_response") if isinstance(data, dict) else None) or {}
    new = resp.get("short_url") or resp.get("mobile_short_url") or resp.get("multi_group_short_url")
    if not new:
        raise ConvertFail(f"没返回推广链接（没备案、PID 不对或不是拼多多商品）: {brief(data, s)}")
    image, comm = None, {}
    m = re.search(r"goods_id=(\d+)", resp.get("mobile_url") or resp.get("url") or "")
    if m:
        try:
            d = await ztk_get(http, "/api/open_pdd_goods_detail_get_new.ashx", _params(s, content=m.group(1)))
            goods = ((d.get("goods_basic_detail_response") or {}).get("goods_list")) or []
            if goods:
                g = goods[0]
                image = g.get("goods_pic") or g.get("goods_image_url")
                comm = _commission(g)
        except Exception:  # noqa: BLE001  拿不到图不影响发送
            pass
    return new, image, comm


def _commission(g):
    """拼多多商品详情里的佣金：promotion_rate 是千分比，价格单位是分。按券后价估每单佣金。只在管理台显示。"""
    try:
        rate = float(g.get("promotion_rate") or 0) / 10          # → %
        price = (float(g.get("min_group_price") or 0) - float(g.get("coupon_discount") or 0)) / 100
    except (TypeError, ValueError):
        return {}
    if rate <= 0:
        return {}
    fee = f"{price * rate / 100:.2f}" if price > 0 else ""
    return {"rate": f"{rate:g}", "fee": fee}
