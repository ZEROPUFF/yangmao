"""管理台：页面本身 + 状态 / 配置 / 日志 / 测试接口。接口格式和 v2 保持一致，admin.html 不用改。"""

import asyncio
import os

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError

from ..integrations.convert import convert_one
from ..log import clear_logs, log, read_logs
from ..paths import ADMIN_HTML_PATH
from ..pipeline.replace import obfuscate
from ..pipeline.rules import clean_groups, merge_groups_into_rules, parse_groups_text, rules_as_groups
from .util import get_svc, read_body

router = APIRouter()

# 管理台可以直接改的字段；密钥类字段单独处理（留空 = 不修改）
EDITABLE_KEYS = (
    "xianbao_poll_seconds", "push_key", "enable_convert", "enable_image",
    "enable_roundup", "roundup_min_links", "max_links_per_post", "min_prose_chars", "tb_link_mode",
    "max_images_per_post", "skip_no_action", "enable_ai_layout",
    "ztk_appkey", "ztk_sid_tb", "tb_pid", "jd_union_id", "app_id",
)
SECRET_KEYS = ("app_secret",)

_background = set()  # 持有后台任务的引用，防止被垃圾回收


@router.get("/", response_class=HTMLResponse)
async def index():
    # 每次现读文件：改 admin.html 刷新浏览器就生效，不用重启
    try:
        with open(ADMIN_HTML_PATH, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return f"<h1>admin.html 缺失</h1><p>应放在 {os.path.dirname(ADMIN_HTML_PATH)} 目录下。</p>"


@router.get("/api/status")
async def status(request: Request):
    svc = get_svc(request)
    s, st = svc.config.get(), svc.state
    return {
        "ws_online": st.ws_online,
        "group_openid_set": bool(s.group_openid),
        "app_id": s.app_id,
        "started_at": st.started_at,
        "last_poll_at": st.last_poll_at,
        "last_poll_sent": st.last_poll_sent,
        "last_error": st.last_error,
        "seen_id": int(svc.store.get_cursor("xianbao_fun") or 0),
        "cursors": {src.id: svc.store.get_cursor(src.id) for src in s.sources},
    }


@router.get("/api/config")
async def get_config(request: Request):
    s = get_svc(request).config.get()
    out = s.model_dump(exclude=set(SECRET_KEYS))
    for k in SECRET_KEYS:
        out[k + "_set"] = bool(getattr(s, k))
    # 所有 AI 接口的 Key 都不往外给，只告诉页面有没有设置
    for name, p in out["ai_profiles"].items():
        p["api_key_set"] = bool(p.pop("api_key", ""))
    out["xianbao_groups"] = rules_as_groups(s.rules)  # 管理台「关键词分组」文本框用
    # 管理台「AI 排版」那几个输入框对应的是排版所用的那套接口
    layout = s.ai_profiles.get(s.ai_layout.profile)
    out["ai_base_url"] = layout.base_url if layout else ""
    out["ai_model"] = layout.model if layout else ""
    out["ai_api_key_set"] = bool(layout and layout.api_key)
    out["enable_ai_review"] = s.ai_review.enabled
    return out


@router.post("/api/config")
async def save_config(request: Request):
    svc = get_svc(request)
    body = await read_body(request)

    if "groups_text" in body:
        groups = parse_groups_text(body["groups_text"])
    else:
        groups = clean_groups(body.get("xianbao_groups"))

    def apply(data):
        for k in EDITABLE_KEYS:
            if k in body:
                data[k] = body[k]
        for k in SECRET_KEYS:
            if body.get(k):
                data[k] = body[k]
        if "enable_ai_review" in body:
            data["ai_review"]["enabled"] = body["enable_ai_review"]
        # 「AI 排版」输入框 → 排版所用的那套接口（Key 留空 = 不修改）
        layout_fields = {"ai_base_url": "base_url", "ai_model": "model", "ai_api_key": "api_key"}
        if any(k in body for k in layout_fields):
            profile = data["ai_profiles"].setdefault(data["ai_layout"]["profile"], {})
            for k, field in layout_fields.items():
                if k in body and (k != "ai_api_key" or body[k]):
                    profile[field] = body[k]
        if groups:
            data["rules"] = merge_groups_into_rules(data["rules"], groups)

    try:
        svc.config.update(apply)
    except ValidationError as e:
        return JSONResponse({"ok": False, "error": e.errors(include_url=False)}, status_code=400)
    log("管理台保存了配置")
    return {"ok": True}


@router.get("/api/logs")
async def logs():
    return {"logs": read_logs(200)}


@router.post("/api/clear-logs")
async def clear():
    clear_logs()
    return {"ok": True}


@router.post("/api/poll-now")
async def poll_now(request: Request):
    task = asyncio.create_task(request.app.state.scheduler.poll_all_once())
    _background.add(task)
    task.add_done_callback(_background.discard)
    return {"ok": True}


@router.post("/api/test-push")
async def test_push(request: Request):
    svc = get_svc(request)
    body = await read_body(request)
    text = str(body.get("text") or "").strip()
    group_openid = svc.config.get().group_openid
    if not text:
        return JSONResponse({"ok": False, "error": "empty text"}, status_code=400)
    if not group_openid:
        return JSONResponse({"ok": False, "error": "group_openid 未捕获"}, status_code=409)
    status, data = await svc.qq.send_text(group_openid, obfuscate(svc.config.get(), text))
    log(f"管理台测试推送: HTTP {status} {data}")
    return {"ok": status in (200, 201), "status": status, "result": data}


@router.post("/api/test-convert")
async def test_convert(request: Request):
    svc = get_svc(request)
    body = await read_body(request)
    link = str(body.get("link") or "").strip()
    if not link:
        return JSONResponse({"ok": False, "error": "empty link"}, status_code=400)
    conv = await convert_one(svc.http, svc.config.get(), link)
    return {"ok": True, **conv.api_view()}
