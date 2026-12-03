"""管理台：页面本身 + 状态 / 配置 / 日志 / 测试接口。

配置读写只有一对接口：GET /api/settings 取完整配置（密钥打码），PUT /api/settings 整体保存。
密钥字段（见 SECRETS，以及各套 AI 接口的 api_key）GET 时不回显，只给一个 xxx_set 标记；PUT 时留空表示不修改。
"""

import asyncio
import json
import os
import re
import time
from types import SimpleNamespace

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import ValidationError

from .. import shots
from ..digest import compose_digest
from ..schedule import build_slot, refresh_all, send_slot
from ..wechat import push_text
from ..stats import build_stats
from ..integrations.ai import chat
from ..integrations.convert import convert_one
from ..integrations.landing import apply_landing
from ..log import clear_logs, log, read_logs, trace
from ..paths import ADMIN_DIST_DIR
from ..pipeline import Pipeline
from ..pipeline.context import OUTCOME_LABELS, PostContext, Skip
from ..pipeline.replace import obfuscate
from ..pipeline.text import ENTRY_RE, add_scheme, tidy
from ..pipeline.steps import (AIReview, Attribution, ConvertLinks, MatchRules, Normalize, OwnLinksOnly, QualityGate,
                              Render)
from ..settings import (
    DEFAULT_AFF_PARAMS, DEFAULT_AFF_TEXT_PATTERNS, DEFAULT_AFF_URL_PATTERNS, DEFAULT_LAYOUT_PROMPT,
    DEFAULT_NOISE_PATTERNS, DEFAULT_NORMALIZE_MAP, DEFAULT_OBFUSCATE_MAP, DEFAULT_PUSH_SLOTS, DEFAULT_REVIEW_PROMPT,
    AIProfile, PushSlot, Settings,
)
from ..sources.base import Item
from .util import get_svc, read_body

router = APIRouter()

# 不回显的密钥：(分组路径, 字段名)
SECRETS = (("qq", "app_secret"), ("convert.zhetaoke", "appkey"), ("convert.pdd", "app_secret"),
           ("convert.taobao.landing", "api_token"), ("wechat", "webhook"))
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
        "group_openid_set": bool(s.qq.group_openid),
        "app_id": s.qq.app_id,
        "started_at": st.started_at,
        "now": time.time(),
        "last_poll_at": st.last_poll_at,
        "last_poll_sent": st.last_poll_sent,
        "last_error": st.last_error,
        "seen_id": int(svc.store.get_cursor("xianbao_fun") or 0),
        "cursors": {src.id: svc.store.get_cursor(src.id) for src in s.sources.items},
        "fetched": st.fetched,
        "counters": dict(st.counters),
        "convert_stats": st.convert_stats,
        "categories": [name for name, _ in st.categories.most_common(30)],
        "recent": list(st.recent)[:150],
        "outcome_labels": OUTCOME_LABELS,
        "warnings": config_warnings(s),
    }


# ---------------- 配置 ----------------

def _node(data, path, create=False):
    """按「a.b」路径取 dict 里的分组；create=True 时缺的层级补成空 dict。"""
    for key in path.split("."):
        nxt = data.get(key) if isinstance(data, dict) else None
        if not isinstance(nxt, dict):
            if not create:
                return None
            nxt = data[key] = {}
        data = nxt
    return data


def masked(s: Settings) -> dict:
    out = s.model_dump()
    for path, key in SECRETS:
        node = _node(out, path)
        node[key + "_set"] = bool(node.get(key))
        node[key] = ""
    for p in out["ai"]["profiles"].values():
        p["api_key_set"] = bool(p.get("api_key"))
        p["api_key"] = ""
    return out


def merge_incoming(body: dict, cur: Settings) -> dict:
    """把页面提交的完整配置还原成可保存的 dict：密钥留空的用原值，去掉页面专用字段。"""
    data = json.loads(json.dumps(body))  # 深拷贝，下面会改嵌套的分组
    old = cur.model_dump()
    for path, key in SECRETS:
        node = _node(data, path, create=True)
        if not str(node.get(key) or "").strip():
            node[key] = _node(old, path)[key]
        node.pop(key + "_set", None)
    ai = _node(data, "ai", create=True)
    profiles = {}
    for name, p in (ai.get("profiles") or {}).items():
        p = dict(p)
        origin = p.pop("_key_from", None) or name
        p.pop("api_key_set", None)
        if not str(p.get("api_key") or "").strip():
            prev = cur.ai.profiles.get(origin)
            p["api_key"] = prev.api_key if prev else ""
        name = str(name).strip()
        if name:
            profiles[name] = p
    ai["profiles"] = profiles
    # 群由群事件自动捕获、在「群和汇总」页单独改（/api/groups/role），保存整份配置时不动，免得旧页面把新捕获的群盖掉
    qq = _node(data, "qq", create=True)
    qq["group_openid"] = cur.qq.group_openid
    qq["chat_groups"] = list(cur.qq.chat_groups)
    qq["full_groups"] = list(cur.qq.full_groups)
    qq["ignored_groups"] = list(cur.qq.ignored_groups)
    return data


def config_warnings(s: Settings) -> list[str]:
    """不会导致保存失败、但多半是配错了的地方。"""
    out = []
    ai = s.ai
    names = set(ai.profiles)
    if ai.review.enabled and ai.review.profile not in names:
        out.append(f"AI 审核的默认接口「{ai.review.profile}」不存在")
    if ai.layout.enabled and ai.layout.profile not in names:
        out.append(f"AI 排版的接口「{ai.layout.profile}」不存在")
    fb = ai.layout.fallback_profile.strip()
    if ai.layout.enabled and fb and fb not in names:
        out.append(f"AI 排版的兜底接口「{fb}」不存在")
    for r in s.rules:
        if r.ai_review.enabled and r.ai_review.profile and r.ai_review.profile not in names:
            out.append(f"规则「{r.name}」的 AI 审核接口「{r.ai_review.profile}」不存在")
    if any(r.ai_review.enabled for r in s.rules) and not ai.review.enabled:
        out.append("有规则开了 AI 审核，但 AI 审核总开关是关的，这些规则目前不会审核")
    for name, p in ai.profiles.items():
        if not p.usable:
            out.append(f"AI 接口「{name}」的地址、模型或 Key 没填完整")
    if not s.server.push_key:
        out.append("没有设置 /push 推送密钥，外部推送会被全部拒绝")
    c = s.convert
    if c.enabled and not c.zhetaoke.appkey:
        out.append("转链开着，但没填折淘客 AppKey，所有链接都不会转")
    if c.enabled and c.jd.enabled and not c.jd.union_id:
        out.append("京东转链开着，但没填京东 unionId")
    if c.enabled and c.taobao.enabled and not (c.taobao.sid and c.taobao.pid):
        out.append("淘宝转链开着，但淘宝 SID 或 PID 没填")
    wx = s.wechat
    if wx.enabled and wx.webhook and "qyapi.weixin.qq.com" not in wx.webhook and not re.fullmatch(r"[\w-]{20,}", wx.webhook):
        out.append("微信 webhook 看着不对：要填企业微信群机器人的地址（https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…）或其中的 key")
    if s.qq.full_groups and s.send.mode == "realtime":
        out.append("现在是实时模式：发报群和直发群都会收到每一条线报；想让发报群只收汇总，在「群和汇总」切到汇总模式")
    sch = s.schedule
    if sch.enabled and not (c.zhetaoke.appkey and c.taobao.sid) and any(
            l.kind != "manual" for slot in sch.slots for l in slot.links):
        out.append("定时推送里有美团 / 饿了么入口，但没填折淘客 AppKey 或淘宝 SID，这些入口生成不了")
    for slot in sch.slots:
        missing = [n for n in slot.scenes if n not in sch.scenes]
        if missing:
            out.append(f"定时推送「{slot.name}」用的场景「{'、'.join(missing)}」不存在（可能改了名字），这部分不会附线报")
    names = [slot.name for slot in sch.slots]
    if len(set(names)) != len(names):
        out.append("定时推送有重名的时段，每段每天只发一次是按名字记的，重名的只会发其中一个")
    lp = c.taobao.landing
    if lp.enabled and not (lp.base_url.startswith("https://") and lp.api_token):
        out.append("领券落地页开着，但 Worker 地址（要 https://）或密钥没填，先照常发淘口令")
    pdd = [c.pdd.app_key, c.pdd.app_secret, c.pdd.pid]
    if c.enabled and c.pdd.enabled and not all(pdd):
        out.append("拼多多转链开着，但 App Key、App Secret、PID 没填全")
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
            "push_slots": DEFAULT_PUSH_SLOTS,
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
    svc = get_svc(request)
    store = svc.store
    return {**store.db_summary(), "cursors_list": store.list_cursors(),
            "records_days": svc.config.get().storage.records_days}


@router.get("/api/digest")
async def digest_status(request: Request):
    """汇总：攒着还没发的、最近 24 小时的（含编号、被要了几次）、下一次汇总的预览。"""
    svc = get_svc(request)
    s = svc.config.get()
    pending = svc.store.pending_digest()
    recent = svc.store.recent_digest(time.time() - 86400)
    preview = compose_digest(s, pending, pending[0]["created_at"], time.time())[0] if pending else ""
    keep = ("id", "code", "title", "goods_main", "goods_sub", "price", "per_unit", "created_at", "digest_at", "requests")
    return {
        "mode": s.send.mode, "pending": len(pending), "preview": preview,
        "recent": [{k: r[k] for k in keep} for r in recent[:300]],
        "chat_groups": s.qq.chat_groups, "group_openid": s.qq.group_openid,
    }


@router.get("/api/groups")
async def groups_list(request: Request):
    """机器人见过的群和各自的用途：target = 发报群（实时 / 汇总 / 定时推送），full = 直发群（每条线报马上发），
    chat = 聊天群（只回复 @），none = 不用。sent_today：今天发到这个群的线报条数（汇总、定时推送不算）。"""
    svc = get_svc(request)
    q = svc.config.get().qq
    seen = {g["openid"]: g for g in svc.store.list_groups()}
    for gid in [q.group_openid, *q.full_groups, *q.chat_groups]:   # 配置里有、但还没记录过事件的（升级前捕获的）
        if gid and gid not in seen:
            seen[gid] = {"openid": gid, "first_at": None, "last_at": None, "last_event": "", "last_text": "",
                         "last_text_at": None, "events": 0}
    t = time.localtime()
    counts = svc.store.delivered_counts(time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)))
    out = []
    for g in seen.values():
        gid = g["openid"]
        role = ("target" if gid == q.group_openid else "full" if gid in q.full_groups
                else "chat" if gid in q.chat_groups else "none")
        out.append({**g, "role": role, "sent_today": counts.get(gid, 0)})
    out.sort(key=lambda g: ({"target": 0, "full": 1, "chat": 2, "none": 3}[g["role"]], g["first_at"] or 0))
    return {"groups": out}


@router.post("/api/groups/role")
async def groups_role(request: Request):
    """改一个群的用途。设成发线报的群时，原来的发线报群变成「不用」（同一时间只有一个发线报的群）。"""
    svc = get_svc(request)
    body = await read_body(request)
    gid, role = str(body.get("openid") or "").strip(), str(body.get("role") or "")
    if not gid or role not in ROLE_NAMES:
        return JSONResponse({"ok": False, "error": "参数不对"}, status_code=400)

    def change(data):
        q = data["qq"]
        lists = {k: [g for g in q.get(k) or [] if g != gid] for k in ("chat_groups", "full_groups", "ignored_groups")}
        if role == "target":
            q["group_openid"] = gid
        elif q.get("group_openid") == gid:
            q["group_openid"] = ""
        if role == "chat":
            lists["chat_groups"].append(gid)
        elif role == "full":
            lists["full_groups"].append(gid)
        elif role == "none":
            lists["ignored_groups"].append(gid)   # 以后再有这个群的事件，也不会自动记成聊天群
        q.update(lists)

    svc.config.update(change)
    log(f"管理台把群 {gid[:10]}… 设为「{ROLE_NAMES[role]}」")
    return {"ok": True}


ROLE_NAMES = {"target": "发报群", "full": "直发群", "chat": "聊天群", "none": "不用"}


@router.post("/api/digest/send-now")
async def digest_send_now(request: Request):
    ok, n = await request.app.state.digest.send_now()
    if not n:
        return {"ok": False, "error": "没有攒着的线报"}
    return {"ok": ok, "count": n, "error": "" if ok else "发送失败，看日志"}


# ---------------- 微信 ----------------

@router.get("/api/wechat/outbox")
async def wechat_outbox(request: Request, limit: int = 100):
    return {"items": get_svc(request).store.list_wechat(max(10, min(limit, 300)))}


@router.post("/api/wechat/push")
async def wechat_push(request: Request):
    """把一条微信版文案（重新）推到企业微信群机器人；没给 id 时推一条测试消息。"""
    svc = get_svc(request)
    s = svc.config.get()
    body = await read_body(request)
    item_id = body.get("id")
    if item_id is None:
        ok, why = await push_text(svc, s, "线报小助手：企业微信推送测试，收到就说明 webhook 填对了")
        return {"ok": ok, "error": "" if ok else why}
    item = svc.store.get_wechat(int(item_id))
    if not item:
        return JSONResponse({"ok": False, "error": "找不到这条"}, status_code=404)
    ok, why = await push_text(svc, s, item["text"])
    svc.store.set_wechat_push(item["id"], "ok" if ok else why)
    return {"ok": ok, "error": "" if ok else why}


# ---------------- 定时推送 ----------------
# 预览和「立即发一次」用页面上正在编辑的那一段（不用先保存）；其他设置用已保存的

def _slot_from_body(body):
    try:
        return PushSlot.model_validate(body.get("slot") or {}), None
    except ValidationError as e:
        return None, JSONResponse({"ok": False, "error": "时段设置不对：" + "；".join(
            f"{'.'.join(str(x) for x in err['loc'])} {err['msg']}" for err in e.errors())}, status_code=400)


@router.get("/api/schedule/state")
async def schedule_state(request: Request):
    return request.app.state.pushes.state(get_svc(request).config.get())


def _with_scenes(s, body):
    """页面上还没保存的场景词组也用上（预览、立即发）。"""
    scenes = body.get("scenes")
    if not isinstance(scenes, dict):
        return s
    s = s.model_copy(deep=True)
    s.schedule.scenes = {str(k): [str(w) for w in (v or []) if str(w).strip()] for k, v in scenes.items()}
    return s


@router.post("/api/schedule/preview")
async def schedule_preview(request: Request):
    svc = get_svc(request)
    body = await read_body(request)
    slot, err = _slot_from_body(body)
    if err:
        return err
    text, md, n, picks = await build_slot(svc, _with_scenes(svc.config.get(), body), slot)
    return {"ok": True, "text": text, "markdown": md, "entries": n, "picks": len(picks)}


@router.post("/api/schedule/send-now")
async def schedule_send_now(request: Request):
    svc = get_svc(request)
    body = await read_body(request)
    slot, err = _slot_from_body(body)
    if err:
        return err
    ok = await send_slot(svc, _with_scenes(svc.config.get(), body), slot, rotate=False)
    return {"ok": ok, "error": "" if ok else "发送失败，看日志"}


@router.post("/api/schedule/refresh")
async def schedule_refresh(request: Request):
    svc = get_svc(request)
    ok, bad = await refresh_all(svc, svc.config.get())
    return {"ok": True, "refreshed": ok, "failed": bad}


@router.get("/api/stats")
async def stats_api(request: Request, days: int = 7):
    days = 1 if days <= 1 else min(days, 30)
    return {**build_stats(get_svc(request).store, days), "labels": OUTCOME_LABELS}


@router.get("/api/db/posts")
async def db_posts(request: Request, q: str = "", code: str = "", page: int = 1, size: int = 50):
    size = max(10, min(size, 200))
    page = max(1, page)
    rows, total, codes = get_svc(request).store.query_posts(q.strip()[:100], code[:40], (page - 1) * size, size)
    return {"rows": rows, "total": total, "codes": codes, "labels": OUTCOME_LABELS, "page": page, "size": size}


@router.get("/api/db/posts/{post_id}")
async def db_post(request: Request, post_id: int):
    post = get_svc(request).store.get_post(post_id)
    if not post:
        return JSONResponse({"error": "没有这条记录（可能已过期删除）"}, status_code=404)
    return post


@router.get("/api/db/sent")
async def db_sent(request: Request, q: str = "", rule: str = "", page: int = 1, size: int = 50):
    size = max(10, min(size, 200))
    page = max(1, page)
    rows, total, rules = get_svc(request).store.query_sent(q.strip()[:100], rule[:100], (page - 1) * size, size)
    return {"rows": rows, "total": total, "rules": rules, "page": page, "size": size}


# ---------------- 找图（下单页截图素材） ----------------

_finder = shots.ShotFinder()


@router.get("/api/shots/status")
async def shots_status():
    return {**_finder.status(), "days": shots.list_days()}


@router.post("/api/shots/start")
async def shots_start(request: Request):
    svc = get_svc(request)
    body = await read_body(request)

    def clamp(v, lo, hi, default):
        try:
            return max(lo, min(hi, type(default)(v)))
        except (TypeError, ValueError):
            return default

    ok = _finder.start(
        svc.http, svc.config.get(),
        pages=clamp(body.get("pages"), 1, 30, 3),
        min_off=clamp(body.get("min_off"), 0.1, 0.95, 0.5),
        daily_only=bool(body.get("daily_only", True)),
        sent_only=bool(body.get("sent_only", False)),
        rescan=bool(body.get("rescan", False)),
    )
    if not ok:
        return JSONResponse({"ok": False, "error": "已经在找了，等这一轮跑完"}, status_code=409)
    return {"ok": True}


@router.post("/api/shots/stop")
async def shots_stop():
    return {"ok": _finder.stop()}


@router.get("/api/shots/list")
async def shots_list(day: str):
    return {"items": shots.list_items(day)}


@router.get("/api/shots/img/{day}/{file}")
async def shots_img(day: str, file: str):
    path = shots.image_path(day, file)
    if not path:
        return JSONResponse({"ok": False, "error": "图片不存在"}, status_code=404)
    return FileResponse(path, headers={"Cache-Control": "max-age=86400"})


@router.post("/api/shots/delete")
async def shots_delete(request: Request):
    body = await read_body(request)
    ok = shots.delete_item(str(body.get("day") or ""), str(body.get("file") or ""))
    return {"ok": ok} if ok else JSONResponse({"ok": False, "error": "图片不存在"}, status_code=404)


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
    group_openid = svc.config.get().qq.group_openid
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
    s = svc.config.get()
    conv = await convert_one(svc.http, s, link, "管理台测试")
    landing = await apply_landing(svc.http, s, conv, "管理台测试")
    return {"ok": True, **conv.api_view(), "landing": conv.url if landing else ""}


@router.post("/api/convert-text")
async def convert_text_api(request: Request):
    """一键换成自己的：贴一整段线报，按发群时同样的规则处理（还原中转链接、转链、去掉换不了的、淘宝落地页 / 口令），
    返回 QQ 版和微信版正文。第一行当标题。不发送、不记处理记录。"""
    svc = get_svc(request)
    body = await read_body(request)
    raw = str(body.get("text") or "").strip()
    if not raw:
        return JSONResponse({"ok": False, "error": "内容为空"}, status_code=400)
    s = svc.config.get().model_copy(deep=True)
    s.wechat.enabled = True          # 两个版本都出
    s.filter.own.search_codes = False   # 自己贴的，不因为搜索码整条拦
    title, _, rest = raw.partition("\n")
    title, rest = title.strip(), rest.strip()
    if ENTRY_RE.search(add_scheme(title)):
        # 第一行里有链接 / 口令：标题不转链，整段都当正文，标题只留文字（否则原链接会原样留在标题行）
        rest = raw
        title = tidy(ENTRY_RE.sub(" ", add_scheme(title)))
    item = Item(source="manual", source_id=str(int(time.time() * 1000)), title=title,
                text=rest or title, cursor="", url="", images=[])
    ctx = PostContext(item=item, settings=s, rule=SimpleNamespace(name="手动", display_label="好价", allow_text_only=True))
    with trace() as events:
        for step in (Normalize(), Attribution(), ConvertLinks(), OwnLinksOnly(), Render()):
            result = await step.run(ctx, svc)
            if isinstance(result, Skip):
                return {"ok": False, "error": result.reason, "events": [e[1] for e in events]}
    links = [{"original": u, "url": ll.conv.url or "", "commission": ll.conv.commission} for u, ll in ctx.links.items()]
    return {"ok": True, "qq": ctx.text, "wechat": ctx.wechat_text, "removed": ctx.others_removed, "links": links,
            "events": [e[1] for e in events]}


@router.post("/api/test-ai")
async def test_ai(request: Request):
    """测一套 AI 接口能不能用。页面传当前编辑中的接口配置；Key 留空就用已保存的。"""
    svc = get_svc(request)
    body = await read_body(request)
    p = dict(body.get("profile") or {})
    origin = p.pop("_key_from", None) or body.get("name") or ""
    p.pop("api_key_set", None)
    if not str(p.get("api_key") or "").strip():
        old = svc.config.get().ai.profiles.get(origin)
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
