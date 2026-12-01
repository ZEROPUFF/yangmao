"""WebSocket 网关：保持机器人在线，从群事件里捕获群（发线报的群 / 聊天群），处理群友 @机器人 的消息。"""

import asyncio
import json

import websockets

from ..digest import handle_at_message
from ..log import log
from .api import BASE, request_json

INTENTS_GROUP_AND_C2C = 1 << 25  # 群聊与单聊事件
GROUP_EVENTS = ("GROUP_ADD_ROBOT", "GROUP_AT_MESSAGE_CREATE", "GROUP_MESSAGE_CREATE")


async def run_gateway(svc, tokens):
    backoff = 5
    while True:
        try:
            status, gw = await request_json(svc.http, "GET", BASE + "/gateway", token=await tokens.get())
            if status != 200 or "url" not in gw:
                raise RuntimeError(f"获取网关失败: HTTP {status} {gw}")
            log(f"连接网关 {gw['url']}")
            async with websockets.connect(gw["url"], max_size=8 * 1024 * 1024) as ws:
                hello = json.loads(await ws.recv())
                interval = hello["d"]["heartbeat_interval"] / 1000.0
                await ws.send(json.dumps({
                    "op": 2,
                    "d": {
                        "token": "QQBot " + await tokens.get(),
                        "intents": INTENTS_GROUP_AND_C2C,
                        "shard": [0, 1],
                        "properties": {"$os": "windows", "$browser": "xianbao-forwarder", "$device": "xianbao-forwarder"},
                    },
                }))
                seq = {"value": None}

                async def heartbeat():
                    while True:
                        await asyncio.sleep(interval)
                        await ws.send(json.dumps({"op": 1, "d": seq["value"]}))

                hb = asyncio.create_task(heartbeat())
                backoff = 5
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        if msg.get("s") is not None:
                            seq["value"] = msg["s"]
                        op = msg.get("op")
                        if op == 0:
                            await on_dispatch(svc, msg.get("t", ""), msg.get("d") or {})
                        elif op == 7:
                            log("服务器要求重连")
                            break
                        elif op == 9:
                            log("会话失效，重新登录")
                            break
                finally:
                    hb.cancel()
                    svc.state.ws_online = False
        except Exception as e:  # 断线自动重连
            svc.state.ws_online = False
            log(f"连接异常: {e}；{backoff} 秒后重连")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


_tasks = set()


def remember_group(svc, group_openid, event_type):
    """第一个捕获到的群是发线报的群（qq.group_openid）；之后再捕获到的别的群记成聊天群，线报不往那里发。
    以前的版本会把发线报的群换成最新捕获的群，拉进聊天群后线报就跑过去了。"""
    q = svc.config.get().qq
    if not q.group_openid and group_openid not in q.chat_groups and group_openid not in q.ignored_groups:
        svc.config.update(lambda data: data["qq"].update(group_openid=group_openid))
        log(f"已捕获发线报的群: {group_openid}（事件 {event_type}）")
    elif group_openid != q.group_openid and group_openid not in q.chat_groups and group_openid not in q.ignored_groups:
        svc.config.update(lambda data: data["qq"].update(chat_groups=[*q.chat_groups, group_openid]))
        log(f"已捕获聊天群: {group_openid}（事件 {event_type}），群友在这里 @机器人 发编号取链接；线报不往这里发")


async def on_dispatch(svc, event_type, d):
    if event_type == "READY":
        svc.state.ws_online = True
        user = d.get("user") or {}
        log(f"已上线: {user.get('username', '')}（session {d.get('session_id', '')}）")
        return
    if event_type in GROUP_EVENTS:
        group_openid = d.get("group_openid", "")
        if not group_openid:
            return
        is_at = event_type == "GROUP_AT_MESSAGE_CREATE"
        try:
            svc.store.touch_group(group_openid, event_type, (d.get("content") or "").strip() if is_at else None)
        except Exception as e:  # noqa: BLE001
            log(f"记录群信息失败: {e}")
        remember_group(svc, group_openid, event_type)
        if is_at and group_openid not in svc.config.get().qq.ignored_groups:
            # 转链、排版要几秒，放到后台做，不卡住网关（心跳、收别的消息）
            task = asyncio.create_task(handle_at_message(svc, d))
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
        return
    if event_type:
        log(f"事件 {event_type}")
