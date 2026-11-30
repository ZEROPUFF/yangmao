"""管理台：页面本身 + 状态 / 配置 / 日志 / 测试接口。

配置读写只有一对接口：GET /api/settings 取完整配置（密钥打码），PUT /api/settings 整体保存。
密钥字段（app_secret、ztk_appkey、各套 AI 接口的 api_key）页面上留空表示不修改。
"""

import asyncio
import os
import time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError

from ..integrations.ai import chat
from ..integrations.convert import convert_one
from ..log import clear_logs, log, read_logs
from ..paths import ADMIN_DIST_DIR
from ..pipeline import Pipeline
from ..pipeline.context import OUTCOME_LABELS
from ..pipeline.replace import obfuscate
from ..pipeline.steps import AIReview, MatchRules, Normalize, QualityGate
from ..settings import (
    DEFAULT_AFF_PARAMS, DEFAULT_AFF_TEXT_PATTERNS, DEFAULT_AFF_URL_PATTERNS, DEFAULT_LAYOUT_PROMPT,
    DEFAULT_NOISE_PATTERNS, DEFAULT_NORMALIZE_MAP, DEFAULT_OBFUSCATE_MAP, DEFAULT_REVIEW_PROMPT, AIProfile, Settings,
)
from ..sources.base import Item
from .util import get_svc, read_body

router = APIRouter()

TOP_SECRETS = ("app_secret", "ztk_appkey", "pdd_app_secret")
_background = set()  # 持有后台任务的引用，防止被垃圾回收


# ---------------- 页面 ----------------

@router.get("/", response_class=HTMLResponse)
async def index():
    # 每次现读文件：重新打包前端后刷新浏览器就生效，不用重启。页面里的 js/css 在 /ui/ 下（见 main.py）
    path = os.path.join(ADMIN_DIST_DIR, "index.html")
    try:
        with open(path, encoding="utf-8") as f:
            return HTMLResponse(f.read(), headers={"Cache-Control": "no-cache"})
    except OSError:
        return HTMLResponse(
            "<h1>管理台页面还没打包</h1><p>在 web 目录运行 <code>pnpm install</code> 和 <code>pnpm build</code>，"
            f"会生成 {ADMIN_DIST_DIR}。</p>", status_code=500)


# ---------------- 状态 ----------------

@router.get("/api/status")
async def status(request: Request):
    svc = get_svc(request)
    s, st = svc.config.get(), svc.state
    return {
        "ws_online": st.ws_online,
        "group_openid_set": bool(s.group_openid),
        "app_id": s.app_id,
        "started_at": st.started_at,
        "now": time.time(),
        "last_poll_at": st.last_poll_at,
        "last_poll_sent": st.last_poll_sent,
        "last_error": st.last_error,
        "seen_id": int(svc.store.get_cursor("xianbao_fun") or 0),
        "cursors": {src.id: svc.store.get_cursor(src.id) for src in s.sources},
        "fetched": st.fetched,
        "counters": dict(st.counters),
        "categories": [name for name, _ in st.categories.most_common(30)],
        "recent": list(st.recent)[:150],
        "outcome_labels": OUTCOME_LABELS,
        "warnings": config_warnings(s),
    }


# ---------------- 配置 ----------------

def masked(s: Settings) -> dict:
    out = s.model_dump()
    for k in TOP_SECRETS:
        out[k + "_set"] = bool(out.get(k))
        out[k] = ""
    for p in out["ai_profiles"].values():
        p["api_key_set"] = bool(p.get("api_key"))
        p["api_key"] = ""
    return out


def merge_incoming(body: dict, cur: Settings) -> dict:
    """把页面提交的完整配置还原成可保存的 dict：密钥留空的用原值，去掉页面专用字段。"""
    data = dict(body)
    for k in TOP_SECRETS:
        if not str(data.get(k) or "").strip():
            data[k] = getattr(cur, k)
        data.pop(k + "_set", None)
    profiles = {}
    for name, p in (data.get("ai_profiles") or {}).items():
        p = dict(p)
        origin = p.pop("_key_from", None) or name
        p.pop("api_key_set", None)
        if not str(p.get("api_key") or "").strip():
            old = cur.ai_profiles.get(origin)
            p["api_key"] = old.api_key if old else ""
        name = str(name).strip()
        if name:
            profiles[name] = p
    data["ai_profiles"] = profiles
    data["group_openid"] = cur.group_openid  # 由群事件自动捕获，页面不改
    return data


def config_warnings(s: Settings) -> list[str]:
    """不会导致保存失败、但多半是配错了的地方。"""
    out = []
    names = set(s.ai_profiles)
    if s.ai_review.enabled and s.ai_review.profile not in names:
        out.append(f"AI 审核的默认接口「{s.ai_review.profile}」不存在")
    if s.enable_ai_layout and s.ai_layout.profile not in names:
        out.append(f"AI 排版的接口「{s.ai_layout.profile}」不存在")
    fb = s.ai_layout.fallback_profile.strip()
    if s.enable_ai_layout and fb and fb not in names:
        out.append(f"AI 排版的兜底接口「{fb}」不存在")
    for r in s.rules:
        if r.ai_review.enabled and r.ai_review.profile and r.ai_review.profile not in names:
            out.append(f"规则「{r.name}」的 AI 审核接口「{r.ai_review.profile}」不存在")
    if any(r.ai_review.enabled for r in s.rules) and not s.ai_review.enabled:
        out.append("有规则开了 AI 审核，但 AI 审核总开关是关的，这些规则目前不会审核")
    for name, p in s.ai_profiles.items():
        if not p.usable:
            out.append(f"AI 接口「{name}」的地址、模型或 Key 没填完整")
    if not s.push_key:
        out.append("没有设置 /push 推送密钥，外部推送会被全部拒绝")
    pdd = [s.pdd_app_key, s.pdd_app_secret, s.pdd_pid]
    if any(pdd) and not all(pdd):
        out.append("拼多多的 App Key、App Secret、PID 要三项都填，拼多多链接才会转链")
    return out



def validation_errors(e: ValidationError):
    return [{"loc": ".".join(str(x) for x in err["loc"]), "msg": err["msg"]} for err in e.errors()]


@router.get("/api/settings")
async def get_settings(request: Request):
    s = get_svc(request).config.get()
    return {
        "settings": masked(s),
        "warnings": config_warnings(s),
        "defaults": {
            "review_prompt": DEFAULT_REVIEW_PROMPT,
            "layout_prompt": DEFAULT_LAYOUT_PROMPT,
            "normalize_map": DEFAULT_NORMALIZE_MAP,
            "obfuscate_map": DEFAULT_OBFUSCATE_MAP,
            "noise_patterns": DEFAULT_NOISE_PATTERNS,
            "aff_params": DEFAULT_AFF_PARAMS,
            "aff_url_patterns": DEFAULT_AFF_URL_PATTERNS,
            "aff_text_patterns": DEFAULT_AFF_TEXT_PATTERNS,
        },
    }


@router.put("/api/settings")
async def put_settings(request: Request):
    svc = get_svc(request)
    body = await read_body(request)
    incoming = body.get("settings")
    if not isinstance(incoming, dict):
        return JSONResponse({"ok": False, "errors": [{"loc": "", "msg": "缺少 settings"}]}, status_code=400)
    try:
        data = merge_incoming(incoming, svc.config.get())
        new = svc.config.update(lambda d: (d.clear(), d.update(data)))
    except ValidationError as e:
        return JSONResponse({"ok": False, "errors": validation_errors(e)}, status_code=400)
    log("管理台保存了配置")
    return {"ok": True, "settings": masked(new), "warnings": config_warnings(new)}


# ---------------- 日志 ----------------

@router.get("/api/logs")
async def logs(n: int = 300):
    return {"logs": read_logs(max(1, min(n, 2000)))}


@router.post("/api/clear-logs")
async def clear():
    clear_logs()
    return {"ok": True}


# ---------------- 数据库（只读） ----------------

@router.get("/api/db/summary")
async def db_summary(request: Request):
    store = get_svc(request).store
    return {**store.db_summary(), "cursors_list": store.list_cursors()}


@router.get("/api/db/sent")
async def db_sent(request: Request, q: str = "", rule: str = "", page: int = 1, size: int = 50):
    size = max(10, min(size, 200))
    page = max(1, page)
    rows, total, rules = get_svc(request).store.query_sent(q.strip()[:100], rule[:100], (page - 1) * size, size)
    return {"rows": rows, "total": total, "rules": rules, "page": page, "size": size}


# ---------------- 操作与测试 ----------------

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
        return JSONResponse({"ok": False, "error": "内容为空"}, status_code=400)
    if not group_openid:
        return JSONResponse({"ok": False, "error": "还没捕获目标群：先把机器人拉进群并 @ 它一次"}, status_code=409)
    status_code, data = await svc.qq.send_text(group_openid, obfuscate(svc.config.get(), text))
    log(f"管理台测试推送: HTTP {status_code} {data}")
    ok = status_code in (200, 201)
    return {"ok": ok, "status": status_code, "error": "" if ok else str(data)[:200]}


@router.post("/api/test-convert")
async def test_convert(request: Request):
    svc = get_svc(request)
    body = await read_body(request)
    link = str(body.get("link") or "").strip()
    if not link:
        return JSONResponse({"ok": False, "error": "链接为空"}, status_code=400)
    conv = await convert_one(svc.http, svc.config.get(), link)
    return {"ok": True, **conv.api_view()}


@router.post("/api/test-ai")
async def test_ai(request: Request):
    """测一套 AI 接口能不能用。页面传当前编辑中的接口配置；Key 留空就用已保存的。"""
    svc = get_svc(request)
    body = await read_body(request)
    p = dict(body.get("profile") or {})
    origin = p.pop("_key_from", None) or body.get("name") or ""
    p.pop("api_key_set", None)
    if not str(p.get("api_key") or "").strip():
        old = svc.config.get().ai_profiles.get(origin)
        p["api_key"] = old.api_key if old else ""
    try:
        profile = AIProfile.model_validate(p)
    except ValidationError as e:
        return {"ok": False, "error": str(validation_errors(e))}
    if not profile.usable:
        return {"ok": False, "error": "地址、模型、Key 没填完整"}
    t = time.time()
    try:
        reply = await chat(svc.http, profile, [{"role": "user", "content": "这是连接测试，请只回复两个字：正常"}],
                           temperature=0)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.time() - t, 1)}
    return {"ok": True, "reply": reply[:100], "seconds": round(time.time() - t, 1)}


class _Stop:
    """试规则时放在最后，什么也不做。"""
    name = "stop"

    async def run(self, ctx, svc):
        return None


@router.post("/api/test-rule")
async def test_rule(request: Request):
    """拿一条手写的线报试一遍：变体还原 → 规则匹配 → 内容过滤 → AI 审核。不去重、不转链、不发送。
    传了 settings 就用页面上还没保存的配置来试。"""
    svc = get_svc(request)
    body = await read_body(request)
    title = str(body.get("title") or "").strip()
    if not title:
        return JSONResponse({"ok": False, "error": "标题不能为空"}, status_code=400)
    cur = svc.config.get()
    settings = cur
    if isinstance(body.get("settings"), dict):
        try:
            settings = Settings.model_validate(merge_incoming(body["settings"], cur))
        except ValidationError as e:
            return JSONResponse({"ok": False, "error": "配置有误：" + str(validation_errors(e))[:300]}, status_code=400)
    item = Item(source=str(body.get("source") or "xianbao_fun"), source_id="test", title=title,
                text=str(body.get("text") or ""), cursor="0", category=str(body.get("category") or ""))
    pipe = Pipeline([Normalize(), MatchRules(), QualityGate(), AIReview(), _Stop()])
    outcome = await pipe.process(item, svc, settings)
    passed = outcome.kind == "sent"
    return {
        "ok": True,
        "passed": passed,
        "code": "passed" if passed else outcome.code,
        "label": "通过（后面还会去重、转链再发送）" if passed else OUTCOME_LABELS.get(outcome.code, outcome.code),
        "rule": outcome.rule,
        "reason": outcome.reason,
        "detail": outcome.detail,
    }
