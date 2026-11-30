"""WebSocket 网关：保持机器人在线，并从群事件里捕获 group_openid。"""

import asyncio
import json

import websockets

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
        if svc.config.get().qq.group_openid != group_openid:
            svc.config.update(lambda data: data["qq"].update(group_openid=group_openid))
            log(f"已捕获并保存 group_openid: {group_openid}（事件 {event_type}）")
        else:
            log(f"群事件 {event_type}，group_openid 已记录")
        return
    if event_type:
        log(f"事件 {event_type}")
