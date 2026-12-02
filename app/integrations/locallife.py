"""本地生活领券入口：美团、饿了么（淘宝闪购）的官方活动推广链接，都走折淘客，复用淘宝授权 SID，不用另外开联盟账号。

美团：/api/open_meituan_generateLink.ashx（actId + linkType），返回 {"status": 0, "data": 链接或团口令}
饿了么：/api/open_eleme_generateLink.ashx（activity_id），返回阿里本地生活联盟的整包结果，按 link_type 取其中一项。
"""

from .ztk import ConvertFail, brief, ztk_get

ELEME_KEY = "alibaba_alsc_union_eleme_promotion_officialactivity_get_response"


async def meituan_link(http, s, act_id, link_type="1"):
    """返回 {"value": 链接或团口令, "desc": ""}；没生成出来抛 ConvertFail。"""
    params = {"appkey": s.convert.zhetaoke.appkey, "sid": s.convert.taobao.sid,
              "actId": act_id, "linkType": link_type or "1"}
    d = await ztk_get(http, "/api/open_meituan_generateLink.ashx", params)
    value = d.get("data") if isinstance(d, dict) else None
    if not (isinstance(d, dict) and str(d.get("status")) == "0" and isinstance(value, str) and value.strip()):
        raise ConvertFail(f"美团活动 {act_id} 生成失败 {brief(d, s, 120)}")
    return {"value": value.strip(), "desc": ""}


async def eleme_link(http, s, act_id, link_type="tb_word"):
    """link_type：tb_word = 淘宝口令；ele_word = 闪购 App 口令；h5 = 网页短链。"""
    params = {"appkey": s.convert.zhetaoke.appkey, "sid": s.convert.taobao.sid, "activity_id": act_id}
    d = await ztk_get(http, "/api/open_eleme_generateLink.ashx", params)
    data = ((d or {}).get(ELEME_KEY) or {}).get("data") if isinstance(d, dict) else None
    link = (data or {}).get("link") or {}
    if link_type == "h5":
        value = link.get("h5_short_link") or (link.get("h5_promotion") or {}).get("short_link") or link.get("h5_url")
    elif link_type == "ele_word":
        value = link.get("eleme_word") or (link.get("app_promotion") or {}).get("eleme_word")
    else:
        value = link.get("taobao_word") or (link.get("taobao_promotion") or {}).get("tb_watchword")
        if value:
            value = f"复制这条口令打开淘宝，进闪购领：{value}"
    if not value:
        raise ConvertFail(f"饿了么活动 {act_id} 生成失败 {brief(d, s, 160)}")
    return {"value": str(value).strip(), "desc": str((data or {}).get("description") or "").strip()}


async def make_life_link(http, s, kind, act_id, link_type):
    if not (s.convert.zhetaoke.appkey and s.convert.taobao.sid):
        raise ConvertFail("没填折淘客 AppKey 或淘宝 SID")
    if kind == "meituan":
        return await meituan_link(http, s, act_id, link_type)
    if kind == "eleme":
        return await eleme_link(http, s, act_id, link_type)
    raise ConvertFail(f"不认识的类型 {kind}")
