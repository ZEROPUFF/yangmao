"""价格判定（线报酷接口）：按线报文章 ID 查近 90 天的价格档次。

GET https://new.xianbao.fun/api/v1/price?id={文章ID}，超时 3 秒。
返回的 verdict：best / near 走急单；good 按普通帖发、加一行判定；其余不处理。
任何失败（超时、非 200、不是 JSON、没有 verdict）都返回 None，调用方照原流程走。"""

import re

from ..log import log

PRICE_URL = "https://new.xianbao.fun/api/v1/price"
TIMEOUT = 3
URGENT_VERDICTS = ("best", "near")
GOOD_VERDICTS = ("good",)
# 接口没给 verdict_label 时的兜底文字
DEFAULT_LABELS = {"best": "历史最低", "near": "接近最低", "good": "好价"}


async def fetch_verdict(http, item_id, ref=""):
    """返回 (verdict, label)，失败返回 None。"""
    if not re.fullmatch(r"\d+", str(item_id or "")):
        return None
    try:
        resp = await http.get(PRICE_URL, params={"id": str(item_id)}, timeout=TIMEOUT)
        if resp.status_code != 200:
            log(f"{ref} 价格判定接口 HTTP {resp.status_code}，照原流程发")
            return None
        data = resp.json()
    except Exception as e:  # noqa: BLE001  超时、断网、返回不是 JSON 都走原流程
        log(f"{ref} 价格判定失败（{type(e).__name__}），照原流程发")
        return None
    # 返回结构：{"code": 0, "data": {"price": {"verdict": "...", "verdict_label": "..."}, ...}}
    if not isinstance(data, dict) or data.get("code") != 0:
        log(f"{ref} 价格判定接口返回异常 code={data.get('code') if isinstance(data, dict) else '?'}，照原流程发")
        return None
    # 每一层都检查类型：接口返回的结构不对时只跳过这条，不能抛异常卡住整轮轮询
    body = data.get("data")
    price = body.get("price") if isinstance(body, dict) else None
    if not isinstance(price, dict):
        return None
    verdict = str(price.get("verdict") or "").strip().lower()
    if not verdict:
        return None
    label = str(price.get("verdict_label") or "").strip() or DEFAULT_LABELS.get(verdict, verdict)
    return verdict, label
