#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
线报小助手 · 转发程序 v2（跑在天翼云 Windows 上）

分层结构（改东西时按层找）：
  [配置]  load_config / save_config —— config.json 读写，带默认值合并
  [状态]  STATE —— 运行状态汇总，供管理台读取
  [QQ]    TokenManager / send_group_message / send_group_image —— 官方机器人发送
  [转链]  convert_one —— 折淘客京东/淘宝转链 + 商品图
  [线报]  poll_once —— 拉线报酷开放 API、本地关键词过滤、组装消息
  [事件]  ws_loop —— WebSocket 监听，捕获 group_openid
  [管理]  HTTP 服务 —— /push 推送接口 + 浏览器管理台（改配置/看日志/测试）

管理台：程序启动后在本机浏览器打开 http://127.0.0.1:18080/
依赖：只有 websockets 需要另外安装，其余全部是 Python 标准库。
"""

import asyncio
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = "https://api.bot.qq.com"
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
LOG_PATH = os.path.join(HERE, "forwarder.log")
SEEN_PATH = os.path.join(HERE, "seen.json")

INTENTS_GROUP_AND_C2C = 1 << 25  # 群聊与单聊事件

# ---------------- 日志 ----------------

_log_lock = threading.Lock()


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg)
    with _log_lock:
        print(line, flush=True)
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


def read_logs(n=200):
    try:
        with open(LOG_PATH, encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except OSError:
        return ""


# ---------------- 配置层 ----------------

DEFAULT_XIANBAO_GROUPS = [
    {"name": "号卡情报", "keywords": ["话费", "流量", "套餐", "中国移动", "中国电信", "中国联通", "广电"]},
    {"name": "福利线报", "keywords": ["免费", "VPS", "域名", "红包", "AI额度"]},
]

CONFIG_DEFAULTS = {
    "app_id": "",
    "app_secret": "",
    "group_openid": "",
    "push_host": "127.0.0.1",
    "push_port": 18080,
    "push_key": "xbk-7f3d9",
    "xianbao_poll_seconds": 60,
    "xianbao_groups": DEFAULT_XIANBAO_GROUPS,
    "enable_convert": True,
    "enable_image": True,
    "enable_roundup": True,
    "roundup_min_links": 3,
    "max_links_per_post": 3,
    "min_prose_chars": 12,
    "tb_link_mode": "tpwd",
    "max_images_per_post": 3,
    "skip_no_action": True,
    "enable_ai_layout": False,
    "ai_base_url": "https://api.tokenrouter.com/v1",
    "ai_model": "deepseek/deepseek-v4.1-flash-1017-free",
    "ai_api_key": "",
    "ztk_appkey": "",
    "ztk_sid_tb": "",
    "tb_pid": "",
    "jd_union_id": "",
}


def load_config():
    cfg = dict(CONFIG_DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


# ---------------- 运行状态 ----------------

STATE = {
    "started_at": time.time(),
    "ws_online": False,
    "last_poll_at": 0,
    "last_poll_sent": 0,
    "last_error": "",
}


# ---------------- HTTP 小工具 ----------------

def http_json(method, url, body=None, token=None):
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    if token:
        headers["Authorization"] = "QQBot " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw or "{}")
        except json.JSONDecodeError:
            return e.code, {"raw": raw}


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "xianbao-forwarder/2.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ---------------- QQ 机器人客户端 ----------------

class TokenManager:
    def __init__(self, cfg):
        self.app_id = cfg["app_id"]
        self.app_secret = cfg["app_secret"]
        self._token = ""
        self._expires_at = 0.0
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            if self._token and time.time() < self._expires_at - 300:
                return self._token
            status, data = http_json(
                "POST",
                BASE + "/app/getAppAccessToken",
                {"appId": self.app_id, "clientSecret": self.app_secret},
            )
            if status != 200 or "access_token" not in data:
                raise RuntimeError(f"获取 access_token 失败: HTTP {status} {data}")
            self._token = data["access_token"]
            self._expires_at = time.time() + int(data.get("expires_in", 7200))
            log("access_token 已刷新")
            return self._token


def send_group_message(tokens, group_openid, text):
    """以主动消息（不带 msg_id）向群发送一条文本。"""
    return http_json(
        "POST",
        f"{BASE}/v2/groups/{group_openid}/messages",
        {"content": text, "msg_type": 0},
        token=tokens.get(),
    )


def send_group_image(tokens, group_openid, image_url, label="商品图"):
    """发一张图片到群：先让官方按 URL 拉图拿到 file_info，再发富媒体消息。"""
    status, data = http_json(
        "POST",
        f"{BASE}/v2/groups/{group_openid}/files",
        {"file_type": 1, "url": image_url, "srv_send_msg": False},
        token=tokens.get(),
    )
    file_info = (data or {}).get("file_info")
    if status not in (200, 201) or not file_info:
        return status, data
    return http_json(
        "POST",
        f"{BASE}/v2/groups/{group_openid}/messages",
        {"content": label, "msg_type": 7, "media": {"file_info": file_info}},
        token=tokens.get(),
    )


def send_group_post(tokens, group_openid, text, images):
    """图文发送：第一张图和正文合在同一条消息里（msg_type=7 带正文），
    其余图依次补发；合并失败自动退回老办法（文字一条、图片逐张）。"""
    if isinstance(images, str):
        images = [images]
    images = [u for u in (images or []) if u]
    if images:
        status, data = http_json(
            "POST",
            f"{BASE}/v2/groups/{group_openid}/files",
            {"file_type": 1, "url": images[0], "srv_send_msg": False},
            token=tokens.get(),
        )
        file_info = (data or {}).get("file_info") if isinstance(data, dict) else None
        if status in (200, 201) and file_info:
            s2, d2 = http_json(
                "POST",
                f"{BASE}/v2/groups/{group_openid}/messages",
                {"content": text, "msg_type": 7, "media": {"file_info": file_info}},
                token=tokens.get(),
            )
            if s2 in (200, 201):
                for i, extra_img in enumerate(images[1:], start=2):
                    si, di = send_group_image(tokens, group_openid, extra_img, label=f"商品图{i}")
                    log(f"补发商品图{i}结果: HTTP {si} {di}")
                return s2, d2
            log(f"图文合并发送失败 HTTP {s2} {str(d2)[:120]}，退回分开发送")
    status, resp = send_group_message(tokens, group_openid, text)
    if status in (200, 201):
        for i, img_url in enumerate(images, start=1):
            si, di = send_group_image(tokens, group_openid, img_url, label=f"商品图{i}" if len(images) > 1 else "商品图")
            log(f"商品图{i}发送结果: HTTP {si} {di}")
    return status, resp


# ---------------- 转链层（折淘客） ----------------
# 发群前把正文里的商品链接换成自己的推广链接；任何一步失败都保留原链接。

ZTK_HOSTS = ["https://api.zhetaoke.com:10001", "http://api.zhetaoke.com:20000"]
URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")
JD_HOST_RE = re.compile(r"(u\.jd\.com|item\.jd\.com|3\.cn|jd\.com)", re.I)
TB_HOST_RE = re.compile(r"(taobao\.com|tmall\.com|tb\.cn)", re.I)


def ztk_get(path, params):
    qs = urllib.parse.urlencode(params)
    last = None
    for host in ZTK_HOSTS:
        try:
            req = urllib.request.Request(
                f"{host}{path}?{qs}", headers={"User-Agent": "xianbao-forwarder/2.0"}
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as e:
            last = e
    raise RuntimeError(f"折淘客接口不可达: {last}")


def jd_candidates(link):
    """线报正文里的京东短链常粘着价格文字（如 …mOQLwWQ9.89元），生成几个候选逐个试。"""
    cands = [link]
    m = re.match(r"(https?://u\.jd\.com/)([A-Za-z0-9.\-]+)", link)
    if m:
        base, seg = m.group(1), m.group(2)
        for cand in (
            seg.split(".")[0].rstrip("0123456789"),
            re.sub(r"-\d+$", "", seg).rstrip("0123456789"),
            seg.rstrip("0123456789"),
        ):
            if cand and base + cand not in cands:
                cands.append(base + cand)
    return cands[:3]


def convert_jd(cfg, link):
    """返回 (推广短链, 商品主图, 京口令)；signurl=5 一次调用同时拿到。"""
    for cand in jd_candidates(link):
        data = ztk_get(
            "/api/open_jing_union_open_promotion_byunionid_get.ashx",
            {
                "appkey": cfg["ztk_appkey"],
                "materialId": cand,
                "unionId": cfg["jd_union_id"],
                "chainType": 2,
                "signurl": 5,
            },
        )
        content = data.get("content") or []
        if content:
            c = content[0]
            if c.get("shorturl"):
                return c["shorturl"], c.get("pict_url"), (c.get("tkl") or "").strip() or None
        inner = (data.get("jd_union_open_promotion_byunionid_get_response") or {}).get("result")
        if isinstance(inner, str):
            inner = json.loads(inner)
        short = ((inner or {}).get("data") or {}).get("shortURL")
        if short:
            return short, None, None
    return None, None, None


def tb_extract_long_link(link):
    """m.tb.cn 落地页正文里藏着原帖的 s.click 长链接，扒出来（解析接口吃这个）。"""
    try:
        req = urllib.request.Request(
            link,
            headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = resp.read(400_000).decode("utf-8", "replace")
        m = re.search(r"https://s\.click\.taobao\.com/t\?[^\"\'\s<>]+", body) or re.search(
            r"https://uland\.taobao\.com/coupon/edetail\?[^\"\'\s<>]+", body
        )
        if m:
            return m.group(0).replace("&amp;", "&")
    except Exception:
        pass
    return None


def convert_tb(cfg, link):
    """淘宝转链：先解析商品编号拿到字符串ID，再高佣转链。返回 (推广链接, 淘口令, 商品图)。
    解析顺序：短链落地页里的 s.click 长链接（最稳）→ 短链本身。"""
    if "m.tb.cn" in link:
        link = link.rstrip("=")  # 原帖里短链尾巴常粘连 === 之类的脏字符
    base = {"appkey": cfg["ztk_appkey"], "sid": cfg["ztk_sid_tb"], "pid": cfg["tb_pid"]}
    link_candidates = [link]
    m = re.match(r"(https?://(?:m|s)\.tb\.cn/h\.)([A-Za-z0-9]+)", link)
    if m and len(m.group(2)) > 7:
        link_candidates.append(m.group(1) + m.group(2)[:7])  # 正文数字常粘在短码尾巴上
    contents = []
    for cand in link_candidates:
        long_link = tb_extract_long_link(cand)
        if long_link:
            contents.append(long_link)
    contents.extend(link_candidates)
    item_id = None
    for content in contents:
        try:
            d1 = ztk_get("/api/open_shangpin_id.ashx", {**base, "content": content, "type": 1})
        except Exception as e:
            log(f"淘宝解析接口不可达: {e}")
            return None, None, None
        if isinstance(d1, dict) and d1.get("item_id"):
            item_id = d1["item_id"]
            break
        log(f"淘宝解析未成功: {str(d1)[:150]}")
    if not item_id:
        return None, None, None
    try:
        d2 = ztk_get("/api/open_gaoyongzhuanlian.ashx", {**base, "num_iid": item_id, "signurl": 5})
    except Exception as e:
        log(f"淘宝转链接口不可达: {e}")
        return None, None, None
    content = d2.get("content") or []
    if not content:
        log(f"淘宝转链未成功: {str(d2)[:180]}")
        return None, None, None
    c = content[0]
    new = c.get("coupon_click_url") or c.get("shorturl2") or c.get("shorturl") or c.get("item_url")
    return new, c.get("tkl"), c.get("pict_url")


def tb_image(link):
    """淘宝商品图兜底：自己抓落地页找 og:image，失败返回 None（不影响发送）。"""
    try:
        req = urllib.request.Request(
            link,
            headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = resp.read(400_000).decode("utf-8", "replace")
        m = re.search(r'property="og:image"\s+content="([^"]+)"', body)
        if m:
            url = m.group(1)
            return "https:" + url if url.startswith("//") else url
        m = re.search(r"https?://img\.alicdn\.com/[^\"\s']+\.(?:jpg|png|webp)", body)
        if m:
            return m.group(0)
    except Exception:
        pass
    return None


def convert_one(link, cfg):
    """单个链接转链：返回 (新链接或 None, 商品图或 None, 附加行或 None)。"""
    if not cfg.get("enable_convert", True) or not cfg.get("ztk_appkey"):
        return None, None, None
    link = re.split(r"[^\x00-\x7F]", link)[0].rstrip(".,;:!?)")
    new, image, extra = None, None, None
    try:
        if JD_HOST_RE.search(link) and cfg.get("jd_union_id"):
            new, image, jkl = convert_jd(cfg, link)
            if jkl:
                extra = f"复制这条京口令打开京东：{jkl}"
        elif TB_HOST_RE.search(link):
            if cfg.get("ztk_sid_tb") and cfg.get("tb_pid"):
                new, tpwd, image = convert_tb(cfg, link)
                if tpwd:
                    extra = f"复制这条淘口令打开淘宝：{tpwd}"
                    if cfg.get("tb_link_mode", "tpwd") != "link":
                        new = False  # 口令模式：不再输出那条长链接，消息里只留口令
            if image is None:
                image = tb_image(link)
    except Exception as e:
        log(f"转链失败（保留原链接）{link}: {e}")
        return None, None, None
    if new:
        log(f"转链成功: {link} -> {new}")
    return new, image, extra


# ---------------- 线报层 ----------------
# 数据源：线报酷官方公开只读 API（免密钥）GET /api/v1/articles
# 本地按关键词分组过滤，只推 last_id 之后的新文章，seen.json 去重。

XIANBAO_API = "https://new.xianbao.fun/api/v1/articles?limit=30"


def load_seen():
    try:
        with open(SEEN_PATH, encoding="utf-8") as f:
            return int(json.load(f).get("last_id", 0))
    except (OSError, ValueError, AttributeError):
        return 0


def save_seen(last_id):
    with open(SEEN_PATH, "w", encoding="utf-8") as f:
        json.dump({"last_id": last_id}, f)


def match_group(item, groups):
    text = (item.get("title") or "") + "\n" + (item.get("excerpt") or "")
    for g in groups:
        for kw in g.get("keywords", []):
            if kw and kw in text:
                return g.get("name", ""), kw
    return None, None


def clean_prose(raw, title):
    """正文清洗：去掉链接、去掉与标题重复的部分、折叠空白、整段截断不切链接。"""
    text = URL_RE.sub("", raw or "")
    text = " ".join(text.split())
    if title and title in text:
        text = text.replace(title, "", 1).strip(" ，。·:：")
    text = text.strip(" 、。，·…—-~")
    if len(text) > 140:
        cut = text[:140]
        for sep in ("。", "，", "、", " "):
            idx = cut.rfind(sep)
            if idx > 80:
                cut = cut[:idx]
                break
        text = cut.rstrip(" ，。")
    return text


AI_SYSTEM_PROMPT = (
    "你是QQ群线报排版助手。把给定的线报正文整理成干净易读的群消息正文："
    "保留所有价格、优惠力度、规格、领取步骤等关键信息，数字和金额一字不改；"
    "删掉重复出现的标题、口水话、乱码和无意义符号；"
    "不要添加原文没有的信息，不要输出链接、不要输出口令、不要用Markdown；"
    "控制在150字以内，可自然分行。"
)


def ai_rewrite_prose(cfg, title, raw_text):
    """用 OpenAI 兼容接口重写正文，只排版不碰链接口令；任何异常都返回 None 走老排版。"""
    key = (cfg.get("ai_api_key") or "").strip()
    base = (cfg.get("ai_base_url") or "").strip().rstrip("/")
    model = (cfg.get("ai_model") or "").strip()
    if not key or not base or not model:
        return None
    text = URL_RE.sub("", raw_text or "")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < 10:
        return None
    payload = {
        "model": model,
        "temperature": 0.3,
        "messages": [
            {"role": "system", "content": AI_SYSTEM_PROMPT},
            {"role": "user", "content": f"标题：{title}\n正文：{text[:1200]}"},
        ],
    }
    try:
        req = urllib.request.Request(
            base + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        out = (data["choices"][0]["message"]["content"] or "").strip()
    except Exception as e:
        log(f"AI 排版失败（用老排版）: {e}")
        return None
    # 安全闸：空的、过长的、夹带链接或口令的一律不用——口令只能由转链生成
    if not out or len(out) > 400 or "http" in out or TKL_TEXT_RE.search(out):
        log("AI 排版结果不合规（用老排版）")
        return None
    log("AI 排版已应用")
    return out


FILLER_MARK_RE = re.compile(r"(?:凑单推荐|推荐凑单|凑单商品|凑单)\s*[:：]")


def build_message(name, item, cfg):
    """组装一条群消息：返回 (文本, [商品图], 是否合集)。
    结构：主产品在前（链接/口令 + 主图），凑单推荐在后单独成段、不配图——
    凑单品的图混进来会让人误以为那才是主产品。"""
    title = (item.get("title") or "").strip()
    raw = item.get("excerpt") or ""
    found = []  # [(url, 在原文中的位置)]
    seen = set()
    for m in URL_RE.finditer(raw):
        u = m.group(0).rstrip(".,;:!?)")
        if u not in seen:
            seen.add(u)
            found.append((u, m.start()))
    # 分区：原文有"凑单推荐："标记按标记分；没有标记时第一条是主品、其余算凑单
    marker = FILLER_MARK_RE.search(raw)
    main_links, filler_links = [], []
    for i, (u, pos) in enumerate(found):
        if (marker and pos > marker.start()) or (not marker and i > 0):
            filler_links.append(u)
        else:
            main_links.append(u)
    max_links = max(1, int(cfg.get("max_links_per_post", 3) or 3))

    def render(urls, with_image):
        lines, imgs, hp = [], [], False
        for u in urls[:max_links]:
            new, img, extra = convert_one(u, cfg)
            if new is not False:
                lines.append(new or u)
            if extra:
                lines.append(extra)
            # 单品证据：转出了商品图，或淘宝转出了淘口令（京东会场链接只有短链不算）
            if img or (extra and "淘口令" in extra):
                hp = True
            if with_image and img and img not in imgs:
                imgs.append(img)
        return lines, imgs, hp

    main_lines, images, hp_main = render(main_links, True)
    filler_lines, _, hp_filler = render(filler_links, False)
    has_product = hp_main or hp_filler
    # 合集帖判定：一帖塞了多个链接、且没有一个是真单品（多为活动会场链接拼盘）
    is_roundup = len(found) >= int(cfg.get("roundup_min_links", 3) or 3) and not has_product
    label = "合集" if is_roundup else name
    prose_raw = raw[:marker.start()] if marker else raw
    prose = None
    if cfg.get("enable_ai_layout"):
        prose = ai_rewrite_prose(cfg, title, prose_raw)
    if not prose:
        prose = clean_prose(prose_raw, title)
    prose = re.sub(r"下单\s*[:：]?\s*$", "", prose).rstrip("：:，, ")
    lines = [f"【{label}】{title}"]
    if prose:
        lines.append(prose)
    lines.extend(main_lines)
    if filler_lines:
        if not is_roundup:
            lines.append("凑单推荐：")
        lines.extend(filler_lines)
    if not cfg.get("enable_image", True):
        images = []
    max_images = max(1, int(cfg.get("max_images_per_post", 3) or 3))
    return "\n".join(lines), images[:max_images], is_roundup


TKL_TEXT_RE = re.compile(r"(?:￥|¥|\$)[A-Za-z0-9]{6,}(?:￥|¥|\$)|！[A-Za-z0-9]{8,}！")
ACTION_MARKERS = ("#小程序", "小程序：", "小程序/", "wxaurl")


def has_actionable(raw):
    """正文里有没有群成员能直接用的东西：链接、淘口令/京口令、微信小程序标记。"""
    if not raw:
        return False
    if URL_RE.search(raw) or TKL_TEXT_RE.search(raw):
        return True
    return any(m in raw for m in ACTION_MARKERS)


def poll_once(tokens):
    """跑一轮：拉最新列表，把 last_id 之后的新文章按关键词过滤后发群。返回发送条数。"""
    cfg = load_config()
    groups = cfg.get("xianbao_groups") or DEFAULT_XIANBAO_GROUPS
    data = fetch_json(XIANBAO_API)
    items = (data.get("data") or {}).get("items") or []
    STATE["last_poll_at"] = time.time()
    if not items:
        return 0
    last_id = load_seen()
    newest_id = max(int(it["id"]) for it in items)
    if last_id == 0:
        # 首次运行只记下当前最新 id，不补发历史线报，避免一开局刷屏
        save_seen(newest_id)
        log(f"线报轮询首次运行：已记录最新 id {newest_id}，之后只推新线报")
        return 0
    fresh = [it for it in items if int(it["id"]) > last_id]
    fresh.sort(key=lambda it: int(it["id"]))
    sent = 0
    for it in fresh:
        name, kw = match_group(it, groups)
        if name:
            group_openid = cfg.get("group_openid", "")
            if not group_openid:
                log("线报命中但 group_openid 未捕获，跳过本轮发送")
                return sent
            # 内容太单薄的跳过：原帖就是一张图、文字只有"如图"之类的，不发垃圾消息
            raw = it.get("excerpt") or ""
            if cfg.get("skip_no_action", True) and not has_actionable(raw):
                log(f"线报 {it['id']} 无链接/口令/小程序，纯文字跳过")
                save_seen(int(it["id"]))
                continue
            meaningful = re.sub(r"[^\w\u4e00-\u9fff]+", "", URL_RE.sub("", raw))
            if not URL_RE.search(raw) and len(meaningful) < int(cfg.get("min_prose_chars", 12) or 12):
                log(f"线报 {it['id']} 内容太单薄（无链接、正文无实质内容），跳过")
                save_seen(int(it["id"]))
                continue
            text, images, is_roundup = build_message(name, it, cfg)
            if is_roundup and not cfg.get("enable_roundup", True):
                log(f"线报 {it['id']} 是合集帖且合集开关关闭，跳过")
                save_seen(int(it["id"]))
                continue
            status, resp = send_group_post(tokens, group_openid, text, images)
            log(f"线报 {it['id']} 命中「{name}/{kw}」发送结果: HTTP {status} {resp}")
            if status not in (200, 201):
                return sent  # 发送失败先停，下轮重试这一条
            sent += 1
        save_seen(int(it["id"]))
    STATE["last_poll_sent"] = sent
    return sent


def poll_loop(tokens):
    log("线报酷轮询已启动")
    while True:
        try:
            poll_once(tokens)
            STATE["last_error"] = ""
        except Exception as e:
            STATE["last_error"] = str(e)
            log(f"线报轮询异常: {e}")
        time.sleep(max(10, int(load_config().get("xianbao_poll_seconds", 60))))

# ---------------- 事件层（WebSocket） ----------------

async def ws_loop(cfg, tokens):
    backoff = 5
    while True:
        try:
            import websockets
        except ImportError:
            log("缺少 websockets 库：先运行 install_deps.bat 安装依赖，程序退出")
            raise SystemExit(1)
        try:
            status, gw = http_json("GET", BASE + "/gateway", token=tokens.get())
            if status != 200 or "url" not in gw:
                raise RuntimeError(f"获取网关失败: HTTP {status} {gw}")
            log(f"连接网关 {gw['url']}")
            async with websockets.connect(gw["url"], max_size=8 * 1024 * 1024) as ws:
                hello = json.loads(await ws.recv())
                interval = hello["d"]["heartbeat_interval"] / 1000.0
                identify = {
                    "op": 2,
                    "d": {
                        "token": "QQBot " + tokens.get(),
                        "intents": INTENTS_GROUP_AND_C2C,
                        "shard": [0, 1],
                        "properties": {"$os": "windows", "$browser": "xianbao-forwarder", "$device": "xianbao-forwarder"},
                    },
                }
                await ws.send(json.dumps(identify))
                state = {"seq": None}

                async def heartbeat():
                    while True:
                        await asyncio.sleep(interval)
                        await ws.send(json.dumps({"op": 1, "d": state["seq"]}))

                hb = asyncio.create_task(heartbeat())
                backoff = 5
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        op = msg.get("op")
                        if msg.get("s") is not None:
                            state["seq"] = msg["s"]
                        if op == 0:
                            await on_dispatch(msg.get("t", ""), msg.get("d") or {})
                        elif op == 7:
                            log("服务器要求重连")
                            break
                        elif op == 9:
                            log("会话失效，重新登录")
                            break
                finally:
                    hb.cancel()
                    STATE["ws_online"] = False
        except Exception as e:  # 断线自动重连
            STATE["ws_online"] = False
            log(f"连接异常: {e}；{backoff} 秒后重连")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


async def on_dispatch(event_type, d):
    if event_type == "READY":
        STATE["ws_online"] = True
        user = d.get("user") or {}
        log(f"已上线: {user.get('username', '')}（session {d.get('session_id', '')}）")
        return
    if event_type in ("GROUP_ADD_ROBOT", "GROUP_AT_MESSAGE_CREATE", "GROUP_MESSAGE_CREATE"):
        group_openid = d.get("group_openid", "")
        if group_openid:
            cfg = load_config()
            if cfg.get("group_openid") != group_openid:
                cfg["group_openid"] = group_openid
                save_config(cfg)
                log(f"已捕获并保存 group_openid: {group_openid}（事件 {event_type}）")
            else:
                log(f"群事件 {event_type}，group_openid 已记录")
        return
    if event_type:
        log(f"事件 {event_type}")

# ---------------- 管理层（HTTP：/push 接口 + 浏览器管理台） ----------------

ADMIN_PATH = os.path.join(HERE, "admin.html")


def load_admin_html():
    """管理台页面是独立文件 admin.html（与本程序同目录），改页面不用动代码。"""
    try:
        with open(ADMIN_PATH, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return "<h1>admin.html 缺失</h1><p>请把 admin.html 和 forwarder.py 放在同一目录。</p>"

EDITABLE_KEYS = (
    "xianbao_poll_seconds", "push_key", "enable_convert", "enable_image",
    "enable_roundup", "roundup_min_links", "max_links_per_post", "min_prose_chars", "tb_link_mode",
    "max_images_per_post", "skip_no_action",
    "enable_ai_layout", "ai_base_url", "ai_model",
    "ztk_appkey", "ztk_sid_tb", "tb_pid", "jd_union_id", "app_id",
)


def parse_groups_text(text):
    groups = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        name, _, rest = line.replace("：", ":").partition(":")
        kws = [k.strip() for k in rest.replace("，", ",").split(",") if k.strip()]
        if name.strip() and kws:
            groups.append({"name": name.strip(), "keywords": kws})
    return groups


def make_handler(tokens):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _reply(self, code, obj, ctype="application/json; charset=utf-8"):
            if isinstance(obj, (bytes, str)):
                payload = obj.encode("utf-8") if isinstance(obj, str) else obj
            else:
                payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _body(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
            try:
                return json.loads(raw or "{}")
            except json.JSONDecodeError:
                from urllib.parse import parse_qs

                qs = parse_qs(raw)
                return {k: v[0] for k, v in qs.items()}

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                return self._reply(200, load_admin_html(), "text/html; charset=utf-8")
            if path == "/api/status":
                cfg = load_config()
                return self._reply(200, {
                    "ws_online": STATE["ws_online"],
                    "group_openid_set": bool(cfg.get("group_openid")),
                    "app_id": cfg.get("app_id", ""),
                    "started_at": STATE["started_at"],
                    "last_poll_at": STATE["last_poll_at"],
                    "last_poll_sent": STATE["last_poll_sent"],
                    "last_error": STATE["last_error"],
                    "seen_id": load_seen(),
                })
            if path == "/api/config":
                cfg = load_config()
                out = {k: v for k, v in cfg.items() if k not in ("app_secret", "ai_api_key")}
                out["app_secret_set"] = bool(cfg.get("app_secret"))
                out["ai_api_key_set"] = bool(cfg.get("ai_api_key"))
                return self._reply(200, out)
            if path == "/api/logs":
                return self._reply(200, {"logs": read_logs(200)})
            return self._reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            path = self.path.split("?")[0]
            if path == "/push":
                return self._push()
            body = self._body()
            if path == "/api/config":
                cfg = load_config()
                for k in EDITABLE_KEYS:
                    if k in body:
                        cfg[k] = body[k]
                if body.get("app_secret"):
                    cfg["app_secret"] = body["app_secret"]
                if body.get("ai_api_key"):
                    cfg["ai_api_key"] = body["ai_api_key"]
                if "groups_text" in body:
                    groups = parse_groups_text(body["groups_text"])
                    if groups:
                        cfg["xianbao_groups"] = groups
                save_config(cfg)
                log("管理台保存了配置")
                return self._reply(200, {"ok": True})
            if path == "/api/clear-logs":
                try:
                    open(LOG_PATH, "w", encoding="utf-8").close()
                except OSError:
                    pass
                return self._reply(200, {"ok": True})
            if path == "/api/poll-now":
                threading.Thread(target=poll_once, args=(tokens,), daemon=True).start()
                return self._reply(200, {"ok": True})
            if path == "/api/test-push":
                text = str(body.get("text") or "").strip()
                group_openid = load_config().get("group_openid", "")
                if not text:
                    return self._reply(400, {"ok": False, "error": "empty text"})
                if not group_openid:
                    return self._reply(409, {"ok": False, "error": "group_openid 未捕获"})
                status, data = send_group_message(tokens, group_openid, text)
                log(f"管理台测试推送: HTTP {status} {data}")
                return self._reply(200, {"ok": status in (200, 201), "result": data})
            if path == "/api/test-convert":
                link = str(body.get("link") or "").strip()
                if not link:
                    return self._reply(400, {"ok": False, "error": "empty link"})
                new, image, extra = convert_one(link, load_config())
                return self._reply(200, {"ok": True, "converted": new, "image": image, "extra": extra})
            return self._reply(404, {"ok": False, "error": "not found"})

        def _push(self):
            cfg = load_config()
            if self.headers.get("X-Push-Key", "") != cfg.get("push_key", ""):
                return self._reply(403, {"ok": False, "error": "bad push key"})
            body = self._body()
            text = str(body.get("text") or body.get("msg") or body.get("content") or "").strip()
            if not text:
                return self._reply(400, {"ok": False, "error": "empty text"})
            group_openid = cfg.get("group_openid", "")
            if not group_openid:
                return self._reply(409, {"ok": False, "error": "group_openid 未捕获：先把机器人拉进群并在群里 @ 它一次"})
            status, data = send_group_message(tokens, group_openid, text)
            log(f"/push 发送结果: HTTP {status} {data}")
            if status in (200, 201):
                return self._reply(200, {"ok": True, "result": data})
            return self._reply(502, {"ok": False, "http": status, "result": data})

    return Handler


def start_admin_server(cfg, tokens):
    host = cfg.get("push_host", "127.0.0.1")
    port = int(cfg.get("push_port", 18080))
    server = ThreadingHTTPServer((host, port), make_handler(tokens))
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    log(f"管理台已启动: http://{host}:{port}/ （/push 接口也在这个端口）")
    return server


def main():
    cfg = load_config()
    if not cfg.get("app_id") or not cfg.get("app_secret"):
        print("config.json 里还没填 app_id / app_secret，先填好再启动。")
        try:
            input("按回车退出")
        except EOFError:
            pass
        return
    tokens = TokenManager(cfg)
    start_admin_server(cfg, tokens)
    threading.Thread(target=poll_loop, args=(tokens,), daemon=True).start()
    asyncio.run(ws_loop(cfg, tokens))


if __name__ == "__main__":
    main()
