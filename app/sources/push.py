"""推送型来源：POST /push，外部脚本把内容推进来，原样转发到群里。

请求头 X-Push-Key 必须和配置里的 push_key 一致；push_key 没设置时接口拒绝所有请求。
请求体 JSON 或表单均可，正文字段 text / msg / content 任选其一。
（推送内容不经过规则和转链，只做发出前的文字替换；以后需要的话可以改成构造 Item 走流水线。）
"""

import hmac

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..api.util import get_svc, read_body
from ..log import log
from ..pipeline.replace import obfuscate

router = APIRouter()


@router.post("/push")
async def push(request: Request):
    svc = get_svc(request)
    s = svc.config.get()
    given = request.headers.get("X-Push-Key", "")
    key = s.server.push_key
    if not key or not hmac.compare_digest(given.encode(), key.encode()):
        return JSONResponse({"ok": False, "error": "bad push key"}, status_code=403)
    body = await read_body(request)
    text = str(body.get("text") or body.get("msg") or body.get("content") or "").strip()
    if not text:
        return JSONResponse({"ok": False, "error": "empty text"}, status_code=400)
    if not s.qq.group_openid:
        return JSONResponse(
            {"ok": False, "error": "group_openid 未捕获：先把机器人拉进群并在群里 @ 它一次"}, status_code=409
        )
    status, data = await svc.qq.send_text(s.qq.group_openid, obfuscate(s, text))
    log(f"/push 发送结果: HTTP {status} {data}")
    if status in (200, 201):
        return {"ok": True, "result": data}
    return JSONResponse({"ok": False, "http": status, "result": data}, status_code=502)
