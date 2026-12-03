"""微信渠道（config.json 的 wechat，默认关）。

微信没有能直接往普通微信群发消息的官方接口，所以这里做两件事：
  A. 线报、汇总、定时推送各多渲染一份「微信版」纯文字文案，存进 data.db 的 wechat_outbox，
     管理台「微信」页一键复制，粘贴到微信群；
  B. 填了企业微信群机器人 webhook 的话，同时推到那个企业微信内部群，在手机上长按复制、转发。

微信版和 QQ 版的区别：
  - 纯文字（微信不认 Markdown）；
  - 淘宝发领券落地页链接（开了落地页且生成成功时）；否则发淘口令（微信拦淘宝链接）；京东、拼多多发短链；
  - 汇总不靠编号取链接（微信里没有能 @ 的机器人），每条直接带链接 / 口令，只列 digest_max 条；
  - 美团、饿了么入口按 wechat.meituan_link_type / eleme_link_type 另外生成。
入库、转链、过滤都和 QQ 共用，这里只是换一种方式渲染。
"""

import asyncio
import re

from .log import log

WEBHOOK_BASE = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key="
TEXT_LIMIT = 2000          # 群机器人文本消息最长 2048 字节，留点余量
PUSH_GAP = 3.2             # 群机器人每分钟最多 20 条，两条之间至少隔这么久
_push_lock = asyncio.Lock()


def tkl_line(token):
    return f"复制这条淘口令打开淘宝：{token}"


def wechat_entry(conv):
    """一个转链结果在微信版里放什么：淘宝 → 淘口令；其他 → 推广链接 / 口令行。没有返回 None。"""
    if conv.landing and conv.url:
        return conv.url
    token = (conv.page or {}).get("token")
    if token:
        return tkl_line(token)
    if conv.url and not conv.drop_link:
        return conv.url
    return conv.extra or None


def webhook_url(cfg):
    v = (cfg.webhook or "").strip()
    if not v:
        return ""
    if v.startswith("http"):
        return v
    return WEBHOOK_BASE + v


def _chunks(text, limit=TEXT_LIMIT):
    """按空行切成不超过 limit 字节的几段（群机器人一条消息放不下时）。"""
    if len(text.encode("utf-8")) <= limit:
        return [text]
    out, cur = [], ""
    for block in text.split("\n\n"):
        cand = (cur + "\n\n" + block) if cur else block
        if len(cand.encode("utf-8")) <= limit:
            cur = cand
            continue
        if cur:
            out.append(cur)
        while len(block.encode("utf-8")) > limit:   # 单段太长就硬切
            cut = limit // 3
            out.append(block[:cut])
            block = block[cut:]
        cur = block
    if cur:
        out.append(cur)
    return out


async def push_text(svc, s, text):
    """推到企业微信群机器人。返回 (成没成, 说明)。没填 webhook 返回 (False, "没填 webhook")。"""
    url = webhook_url(s.wechat)
    if not url:
        return False, "没填 webhook"
    async with _push_lock:
        for i, part in enumerate(_chunks(text)):
            if i:
                await asyncio.sleep(PUSH_GAP)
            try:
                resp = await svc.http.post(url, json={"msgtype": "text", "text": {"content": part}}, timeout=10)
                data = resp.json()
            except Exception as e:  # noqa: BLE001
                return False, f"{type(e).__name__}: {e}"
            if data.get("errcode") != 0:
                return False, f"errcode {data.get('errcode')} {str(data.get('errmsg'))[:80]}"
        await asyncio.sleep(PUSH_GAP)
    return True, "ok"


async def publish(svc, s, kind, title, text):
    """存一份微信版文案，填了 webhook 就推过去。kind：post / digest / schedule。失败只写日志。"""
    if not s.wechat.enabled or not text.strip():
        return None
    item_id = svc.store.add_wechat(kind, title, text)
    if webhook_url(s.wechat):
        ok, why = await push_text(svc, s, text)
        svc.store.set_wechat_push(item_id, "ok" if ok else why)
        log(f"微信版「{title[:20]}」推到企业微信" + ("成功" if ok else f"失败：{why}"))
    return item_id


def publish_later(svc, s, kind, title, text):
    """放到后台做，不拖慢 QQ 发送。"""
    if not s.wechat.enabled or not text.strip():
        return
    task = asyncio.create_task(publish(svc, s, kind, title, text))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


_tasks = set()


def strip_md(text):
    """以防万一：去掉 Markdown 记号（微信里会原样显示）。"""
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text or "")
