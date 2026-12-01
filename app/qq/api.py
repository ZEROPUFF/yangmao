"""QQ 机器人 HTTP 接口：token 管理和群消息发送。"""

import asyncio
import json
import time

from ..log import log

BASE = "https://api.bot.qq.com"


async def request_json(http, method, url, body=None, token=None, timeout=20):
    """发请求并把响应解析成 dict。返回 (HTTP 状态码, dict)；非 JSON 响应放进 {"raw": ...}。"""
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "QQBot " + token
    content = json.dumps(body).encode("utf-8") if body is not None else None
    resp = await http.request(method, url, content=content, headers=headers, timeout=timeout)
    raw = resp.text
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        data = {"raw": raw}
    return resp.status_code, data


class TokenManager:
    """按需获取并缓存 access_token。AppID / AppSecret 在管理台改了之后，下次取 token 自动用新的。"""

    def __init__(self, http, config):
        self._http = http
        self._config = config
        self._token = ""
        self._expires_at = 0.0
        self._creds = None
        self._lock = asyncio.Lock()

    async def get(self):
        async with self._lock:
            s = self._config.get()
            creds = (s.qq.app_id, s.qq.app_secret)
            if self._token and creds == self._creds and time.time() < self._expires_at - 300:
                return self._token
            status, data = await request_json(
                self._http, "POST", BASE + "/app/getAppAccessToken",
                {"appId": s.qq.app_id, "clientSecret": s.qq.app_secret},
            )
            if status != 200 or "access_token" not in data:
                raise RuntimeError(f"获取 access_token 失败: HTTP {status} {data}")
            self._token = data["access_token"]
            self._expires_at = time.time() + int(data.get("expires_in", 7200))
            self._creds = creds
            log("access_token 已刷新")
            return self._token


def explain(resp):
    """常见发送错误的中文说明，写进日志；认不出返回空字符串。"""
    code = resp.get("code") if isinstance(resp, dict) else None
    if code in (40034105, 40034102) or "无权限" in str(resp):
        return ("（机器人在这个群没有主动发消息的权限：可能群设错了——在「群和汇总」页看看发线报的是不是这个群；"
                "或者这个群关了机器人的主动消息 / 全员禁言后不让机器人主动发，群主在群设置 › 机器人里打开）")
    return ""


class QQClient:
    def __init__(self, http, tokens):
        self.http = http
        self.tokens = tokens

    async def _call(self, method, path, body=None):
        return await request_json(self.http, method, BASE + path, body, token=await self.tokens.get())

    async def _upload_image(self, group_openid, image_url):
        """让官方按 URL 拉图，返回 (status, data, file_info 或 None)。"""
        status, data = await self._call(
            "POST", f"/v2/groups/{group_openid}/files",
            {"file_type": 1, "url": image_url, "srv_send_msg": False},
        )
        file_info = data.get("file_info") if isinstance(data, dict) else None
        if status not in (200, 201):
            file_info = None
        return status, data, file_info

    async def send_text(self, group_openid, text):
        """以主动消息（不带 msg_id）向群发送一条文本。"""
        return await self._call(
            "POST", f"/v2/groups/{group_openid}/messages", {"content": text, "msg_type": 0}
        )

    async def reply_text(self, group_openid, msg_id, seq, text):
        """被动回复：回复群友 @机器人 的那条消息（带 msg_id，几分钟内有效）。同一条消息回复多次时 seq 递增。"""
        return await self._call(
            "POST", f"/v2/groups/{group_openid}/messages",
            {"content": text, "msg_type": 0, "msg_id": msg_id, "msg_seq": seq},
        )

    async def reply_markdown(self, group_openid, msg_id, seq, content):
        return await self._call(
            "POST", f"/v2/groups/{group_openid}/messages",
            {"msg_type": 2, "markdown": {"content": content}, "msg_id": msg_id, "msg_seq": seq},
        )

    async def send_image(self, group_openid, image_url, label="商品图"):
        """发一张图片：先上传拿 file_info，再发富媒体消息。"""
        status, data, file_info = await self._upload_image(group_openid, image_url)
        if not file_info:
            return status, data
        return await self._call(
            "POST", f"/v2/groups/{group_openid}/messages",
            {"content": label, "msg_type": 7, "media": {"file_info": file_info}},
        )

    async def send_markdown(self, group_openid, content):
        """发一条自定义 Markdown 消息（群聊自 2026-04-23 起所有机器人都能用，不用申请模版）。
        图片写成 ![描述 #宽px #高px](公网地址)，平台自己去下载。"""
        return await self._call(
            "POST", f"/v2/groups/{group_openid}/messages", {"msg_type": 2, "markdown": {"content": content}}
        )

    async def send_post(self, group_openid, text, images):
        """图文发送：第一张图和正文合在同一条消息里，其余图依次补发；
        合并失败自动退回老办法（文字一条、图片逐张）。"""
        images = [u for u in (images or []) if u]
        if images:
            _, _, file_info = await self._upload_image(group_openid, images[0])
            if file_info:
                s2, d2 = await self._call(
                    "POST", f"/v2/groups/{group_openid}/messages",
                    {"content": text, "msg_type": 7, "media": {"file_info": file_info}},
                )
                if s2 in (200, 201):
                    for i, extra_img in enumerate(images[1:], start=2):
                        si, di = await self.send_image(group_openid, extra_img, label=f"商品图{i}")
                        log(f"补发商品图{i}结果: HTTP {si} {di}")
                    return s2, d2
                log(f"图文合并发送失败 HTTP {s2} {str(d2)[:120]}，退回分开发送")
        status, resp = await self.send_text(group_openid, text)
        if status in (200, 201):
            for i, img_url in enumerate(images, start=1):
                label = f"商品图{i}" if len(images) > 1 else "商品图"
                si, di = await self.send_image(group_openid, img_url, label=label)
                log(f"商品图{i}发送结果: HTTP {si} {di}")
        return status, resp
