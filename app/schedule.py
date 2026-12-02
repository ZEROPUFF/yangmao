"""定时推送：按时段（早餐、午饭、下班、夜宵……）往发线报的群发固定的领券入口。

- 配置在 config.json 的 schedule：每段有时刻、星期、标题、几个轮换的正文版本、领券入口列表；
- 美团 / 饿了么入口按活动 ID 用折淘客生成，结果存在 data.db 的 kv 表。每天 refresh_at（默认 4:00）重新生成，
  失败沿用上次的，并写日志；
- 手填的入口和正文里的京东 / 淘宝 / 拼多多链接，发送前换成自己的推广链接（淘宝开了领券落地页就用落地页）；
- 发送是主动消息，只发到发线报的群；汇总模式下照发，不进汇总。程序重启错过了时刻，late_minutes 以内补发，
  每段每天只发一次（记在 kv 表）。
"""

import asyncio
import re
import time
from datetime import datetime

from .digest import _price_text, _short_title
from .integrations.convert import convert_one
from .integrations.landing import apply_landing
from .integrations.locallife import make_life_link
from .log import log
from .pipeline.attribution import allowed_domain
from .pipeline.compose import md_escape, md_link
from .pipeline.replace import obfuscate
from .pipeline.steps.attribution import own_tkl, own_tkl_entry
from .wechat import publish, tkl_line, wechat_entry
from .pipeline.text import TKL_TEXT_RE, URL_RE, extract_links
from .pipeline.unitprice import price_with_unit
from .qq.api import explain

LINK_MAX_AGE = 20 * 3600     # 生成的美团 / 饿了么链接最多用多久就重新生成（每天凌晨也会统一刷新一次）
RETRY_SECONDS = 300          # 发送失败多久后重试（还在补发时间内的话）


def _today(now=None):
    return datetime.fromtimestamp(now or time.time()).strftime("%Y-%m-%d")


def _at(now, hhmm):
    """今天 hh:mm 的时间戳。"""
    t = datetime.fromtimestamp(now)
    h, m = (int(x) for x in hhmm.split(":"))
    return t.replace(hour=h, minute=m, second=0, microsecond=0).timestamp()


def _link_key(link):
    return f"life:{link.kind}:{link.act_id}:{link.link_type}"


async def life_link(svc, s, link, force=False):
    """美团 / 饿了么入口的当前链接：{"value", "desc"}，生成失败用上次的；都没有返回 None。"""
    key = _link_key(link)
    cached, at = svc.store.kv_get(key)
    if cached and not force and time.time() - at < LINK_MAX_AGE:
        return cached
    try:
        fresh = await make_life_link(svc.http, s, link.kind, link.act_id, link.link_type)
        svc.store.kv_set(key, fresh)
        return fresh
    except Exception as e:  # noqa: BLE001
        log(f"定时推送：「{link.name}」生成链接失败（{e}）" + ("，沿用上次的" if cached else ""))
        return cached


async def refresh_all(svc, s):
    """重新生成所有时段用到的美团 / 饿了么链接。返回 (成功数, 失败数)。"""
    seen, ok, bad = set(), 0, 0
    for slot in s.schedule.slots:
        for link in slot.links:
            if link.kind == "manual" or not link.act_id or _link_key(link) in seen:
                continue
            seen.add(_link_key(link))
            _, before = svc.store.kv_get(_link_key(link))
            await life_link(svc, s, link, force=True)
            _, after = svc.store.kv_get(_link_key(link))
            ok, bad = (ok + 1, bad) if after > before else (ok, bad + 1)
    log(f"定时推送：领券链接已刷新，成功 {ok} 个" + (f"，失败 {bad} 个（沿用上次的）" if bad else ""))
    return ok, bad


async def convert_text(svc, s, text, ref, wechat=False):
    """把文字里的京东 / 淘宝 / 拼多多链接换成自己的推广链接（淘宝：落地页 > 口令 > 链接；微信版淘宝只给口令）。
    其他链接原样。"""
    out, last = [], 0
    for m in URL_RE.finditer(text or ""):
        url = m.group(0).rstrip(".,;:!?)")
        conv = await convert_one(svc.http, s, url, ref)
        if wechat:
            new = wechat_entry(conv) or url
            out += [text[last:m.start()], new]
            last = m.start() + len(url)
            continue
        await apply_landing(svc.http, s, conv, ref)
        if conv.url and not conv.drop_link:
            new = conv.url
        elif conv.extra:
            new = conv.extra
        else:
            new = url
        out += [text[last:m.start()], new]
        last = m.start() + len(url)
    out.append((text or "")[last:])
    return "".join(out)


async def slot_entries(svc, s, slot, wechat=False):
    """一个时段要发的领券入口：[(名字, 说明, 链接或口令)]。没生成出来、没填的跳过。
    微信版的美团 / 饿了么按 wechat.meituan_link_type / eleme_link_type 另外生成（缓存也分开）。"""
    entries = []
    for link in slot.links:
        if not link.enabled:
            continue
        if link.kind == "manual":
            if link.url.strip():
                entries.append((link.name, "", await convert_text(svc, s, link.url.strip(), f"定时推送「{slot.name}」",
                                                                  wechat)))
            continue
        if wechat:
            lt = s.wechat.meituan_link_type if link.kind == "meituan" else s.wechat.eleme_link_type
            link = link.model_copy(update={"link_type": lt or link.link_type})
        got = await life_link(svc, s, link)
        if got and got.get("value"):
            entries.append((link.name, got.get("desc") or "", got["value"]))
    return entries


# ---------------- 时段选品 ----------------

PICK_REUSE_HOURS = 20        # 选过的线报多久内不再选（免得早上、中午连着出现同一条）
PICK_LINK_CACHE = 12 * 3600  # 选品转好的链接缓存多久
PICK_PARALLEL = 5            # 选品同时转几条
PICK_TIMEOUT = 15            # 每条选品转链最多等几秒，超时就不选这条


async def pick_link(svc, s, row, wechat=False):
    """一条线报放进选品 / 微信版汇总时用的链接：第一个链接转成自己的推广链接（淘宝：落地页 > 口令；微信版只给口令）；
    没链接用原帖口令换成的自己的口令。row 是 posts 或 digest 表的一行（正文在 raw 或 text）。"""
    key = f"pick:{'wx' if wechat else 'own'}:{row.get('source')}:{row.get('source_id')}"
    cached, at = svc.store.kv_get(key)
    if cached and time.time() - at < PICK_LINK_CACHE:
        return cached
    raw = row.get("raw") or row.get("text") or ""
    ref = f"{'微信版' if wechat else '时段选品'}「{(row.get('title') or '')[:20]}」"
    value = None
    # 只用换成了自己的链接 / 口令（filter.own 关了才用原链接）
    for url in [u for u, is_shop in extract_links(raw) if not is_shop][:3]:
        conv = await convert_one(svc.http, s, url, ref)
        if wechat:
            value = wechat_entry(conv)
        else:
            await apply_landing(svc.http, s, conv, ref)
            if conv.url and not conv.drop_link:
                value = conv.url
            elif conv.extra:
                value = conv.extra
        if not value and (allowed_domain(s, url) or not s.filter.own.enabled):
            value = url
        if value:
            break
    if not value:
        m = TKL_TEXT_RE.search(raw)
        if m and s.filter.own.enabled:
            if wechat:
                mine, _ = await own_tkl(svc, s, m.group(0), ref)
                value = tkl_line(mine) if mine else None
            else:
                new, url, _ = await own_tkl_entry(svc, s, m.group(0), ref)   # 开了落地页优先给落地页
                value = url or (f"复制口令打开淘宝：{new}" if new else None)
        elif m:
            value = f"复制口令打开淘宝：{m.group(0)}"
    if value:
        svc.store.kv_set(key, value)
    return value


def _title_key(title):
    """同一个活动好几个人发：标题去掉空格、数字和符号后，前 14 个字一样就算同一条。"""
    return re.sub(r"[\W\d_]+", "", (title or "").lower())[:14]


def match_picks(s, slot, rows, used):
    """候选线报里挑出命中这个时段场景词的：去掉最近选过的、标题重复的，按价格从低到高（没价格的排后面）。"""
    words = [w.lower() for sc in slot.scenes for w in s.schedule.scenes.get(sc, []) if w.strip()]
    if not words:
        return []
    out, seen = [], set()
    for r in rows:
        t = (r.get("title") or "").replace(" ", "").lower()
        key = _title_key(t)
        if not any(w in t for w in words) or key in used or key in seen:
            continue
        seen.add(key)
        out.append(r)
    out.sort(key=lambda r: (r.get("price") is None, r.get("price") or 0))
    return out


async def links_for(svc, s, rows, limit, wechat=False):
    """一批线报并行取链接（每条限时），返回 [(行, 链接)]，按原顺序、最多 limit 条；取不到的跳过。"""
    cands = rows[: limit * 2]   # 多拿一些候选（有的取不到链接）
    sem = asyncio.Semaphore(PICK_PARALLEL)

    async def one(r):
        async with sem:
            try:
                return await asyncio.wait_for(pick_link(svc, s, r, wechat), PICK_TIMEOUT)
            except Exception as e:  # noqa: BLE001
                log(f"「{(r.get('title') or '')[:20]}」取链接{'超时' if isinstance(e, asyncio.TimeoutError) else '出错'}，跳过: {e}")
                return None

    links = await asyncio.gather(*(one(r) for r in cands))
    return [(r, l) for r, l in zip(cands, links) if l][:limit]


async def slot_picks(svc, s, slot, wechat=False):
    """这个时段要附上的线报：[(行, 链接)]，最多 slot.pick_max 条。没设场景或没命中返回 []。"""
    if not slot.scenes:
        return []
    now = time.time()
    used, _ = svc.store.kv_get("schedule:picked", {})
    used = {k: v for k, v in (used or {}).items() if now - v < PICK_REUSE_HOURS * 3600}
    cands = match_picks(s, slot, svc.store.recent_good_posts(now - slot.pick_hours * 3600), used)
    return await links_for(svc, s, cands, slot.pick_max, wechat)


def mark_picked(svc, picks):
    now = time.time()
    used, _ = svc.store.kv_get("schedule:picked", {})
    used = {k: v for k, v in (used or {}).items() if now - v < PICK_REUSE_HOURS * 3600}
    used.update({_title_key(r.get("title")): now for r, _ in picks})
    svc.store.kv_set("schedule:picked", used)


def _pick_line(s, r):
    price = _price_text({"price": r.get("price"), "per_unit": r.get("price_per_unit")})
    if s.send.unit_price:
        price = price_with_unit(price, r.get("title"))
    return obfuscate(s, price) if price else "", obfuscate(s, _short_title(r.get("title") or "", 30))


# ---------------- 组装、发送 ----------------

def _is_url(v):
    return bool(re.match(r"^https?://\S+$", v))


def render_slot(s, slot, body, entries, picks=()):
    """组装消息 → (纯文字, Markdown)。标题、正文、入口名字按 obfuscate 替换，链接和口令原样。"""
    title = obfuscate(s, slot.title or slot.name)
    text, md = [f"【{title}】"], [f"# {md_escape(title)}"]
    if body.strip():
        b = obfuscate(s, body.strip())
        text.append(b)
        md.append(md_escape(b))
    for name, desc, value in entries:
        head = obfuscate(s, f"{name} {desc}".strip())
        text += ["", head, value]
        md += ["", f"**{md_escape(head)}**", md_link(value) if _is_url(value) else md_escape(value)]
    if picks:
        head = obfuscate(s, "🔥 顺便看看这些好价")
        text += ["", "━━━━━━━━━━", head]
        md += ["", "***", f"**{md_escape(head)}**"]
        for r, value in picks:
            price, name = _pick_line(s, r)
            text += ["", f"{price} {name}".strip(), value]
            md += ["", (f"**{md_escape(price)}** " if price else "") + md_escape(name),
                   md_link(value) if _is_url(value) else md_escape(value)]
    return "\n".join(text), "\n".join(md)


async def build_slot(svc, s, slot, rotate_index=None, wechat=False):
    """返回 (纯文字, Markdown, 领券入口数, 选品)。rotate_index 为 None 时用当前轮到的版本。
    wechat=True 出微信版：淘宝给口令，美团 / 饿了么按微信的链接类型（只用纯文字那份）。"""
    texts = [t for t in slot.texts if t.strip()]
    if rotate_index is None:
        rotate_index, _ = svc.store.kv_get(f"schedule:rot:{slot.name}", 0)
    body = texts[rotate_index % len(texts)] if texts else ""
    body = await convert_text(svc, s, body, f"定时推送「{slot.name}」", wechat) if body else ""
    entries = await slot_entries(svc, s, slot, wechat)
    picks = await slot_picks(svc, s, slot, wechat)
    text, md = render_slot(s, slot, body, entries, picks)
    return text, md, len(entries), picks


async def wechat_slot(svc, s, slot, once=True):
    """定时推送的微信版：存进「微信」页（填了 webhook 就推过去）。once=True 时每段每天只出一次。"""
    wx = s.wechat
    if not (wx.enabled and wx.schedule):
        return
    key = f"wechat:slot:{slot.name}"
    if once and svc.store.kv_get(key)[0] == _today():
        return
    try:
        text, _, n, picks = await build_slot(svc, s, slot, wechat=True)
        if n or picks or any(t.strip() for t in slot.texts):
            await publish(svc, s, "schedule", slot.title or slot.name, text)
        if once:
            svc.store.kv_set(key, _today())
    except Exception as e:  # noqa: BLE001
        log(f"定时推送「{slot.name}」微信版出错: {type(e).__name__}: {e}")


async def wechat_digest(svc, s, rows, start, end):
    """汇总的微信版：微信里没有能 @ 的机器人取链接，每条直接带链接 / 口令，按大类分组，只列 digest_max 条。"""
    wx = s.wechat
    if not (wx.enabled and wx.digest) or not rows:
        return
    key = f"wechat:digest:{rows[0]['id']}-{rows[-1]['id']}"
    if svc.store.kv_get(key)[0]:
        return   # QQ 汇总发送失败重试时，微信版不重复出
    svc.store.kv_set(key, 1)
    try:
        from .digest import CATEGORY_ICONS, UNKNOWN   # 放这里：digest 也会引用本模块
        order = sorted(rows, key=lambda r: (r.get("price") is None, r.get("price") or 0))
        picked = await links_for(svc, s, order, wx.digest_max, wechat=True)
        if not picked:
            log("汇总微信版：没有取到链接的线报，跳过")
            return
        span = f"{datetime.fromtimestamp(start):%H:%M}–{datetime.fromtimestamp(end):%H:%M}"
        title = obfuscate(s, f"线报汇总 {span}")
        text = [f"📢【{title}】精选 {len(picked)} 条", "━━━━━━━━━━"]
        for r, value in picked:
            icon = CATEGORY_ICONS.get(r.get("goods_main") or UNKNOWN, "📦")
            price, name = _pick_line(s, {**r, "price_per_unit": r.get("price_per_unit", r.get("per_unit"))})
            text += ["", f"{icon} {name} {price}".rstrip(), value]
        await publish(svc, s, "digest", f"线报汇总 {span}", "\n".join(text))
    except Exception as e:  # noqa: BLE001
        log(f"汇总微信版出错: {type(e).__name__}: {e}")


async def send_slot(svc, s, slot, rotate=True):
    """发一次，成功返回 True。Markdown 失败改发纯文字。微信版另外出一份，和 QQ 发没发成功无关。"""
    await wechat_slot(svc, s, slot, once=rotate)
    gid = s.qq.group_openid
    if not gid:
        log(f"定时推送「{slot.name}」：还没设发线报的群，先不发")
        return False
    text, md, n, picks = await build_slot(svc, s, slot)
    if not n and not picks and not any(t.strip() for t in slot.texts):
        log(f"定时推送「{slot.name}」：没有可发的领券入口、正文和选品，跳过")
        return True
    status, resp = await svc.qq.send_markdown(gid, md)
    if status not in (200, 201):
        log(f"定时推送「{slot.name}」Markdown 发送失败 HTTP {status} {str(resp)[:160]}，改发纯文字")
        status, resp = await svc.qq.send_text(gid, text)
    ok = status in (200, 201)
    log(f"定时推送「{slot.name}」（{n} 个入口，{len(picks)} 条选品）发到群 {gid[:10]}… 结果: HTTP {status} {str(resp)[:160]}"
        + ("" if ok else explain(resp)))
    if ok and picks:
        mark_picked(svc, picks)
    if ok and rotate:
        idx, _ = svc.store.kv_get(f"schedule:rot:{slot.name}", 0)
        svc.store.kv_set(f"schedule:rot:{slot.name}", int(idx) + 1)
    return ok


class ScheduleRunner:
    def __init__(self, svc):
        self.svc = svc
        self.retry_after = {}
        self._lock = asyncio.Lock()

    def due(self, s, now):
        """现在该发的时段。"""
        out = []
        weekday = datetime.fromtimestamp(now).isoweekday()
        for slot in s.schedule.slots:
            if not slot.enabled or weekday not in slot.days:
                continue
            at = _at(now, slot.time)
            if not (at <= now <= at + s.schedule.late_minutes * 60):
                continue
            last, _ = self.svc.store.kv_get(f"schedule:sent:{slot.name}")
            if last == _today(now) or now < self.retry_after.get(slot.name, 0):
                continue
            out.append(slot)
        return out

    async def tick(self):
        s = self.svc.config.get()
        if not s.schedule.enabled:
            return
        now = time.time()
        refreshed, _ = self.svc.store.kv_get("schedule:refreshed")
        if refreshed != _today(now) and now >= _at(now, s.schedule.refresh_at):
            self.svc.store.kv_set("schedule:refreshed", _today(now))
            await refresh_all(self.svc, s)
        for slot in self.due(s, now):
            async with self._lock:
                if await send_slot(self.svc, s, slot):
                    self.svc.store.kv_set(f"schedule:sent:{slot.name}", _today(now))
                else:
                    self.retry_after[slot.name] = now + RETRY_SECONDS

    async def run(self):
        while True:
            try:
                await self.tick()
            except Exception as e:  # noqa: BLE001
                log(f"定时推送出错: {type(e).__name__}: {e}")
            await asyncio.sleep(20)

    def state(self, s):
        """管理台显示用：每段今天发了没有、下一个版本是第几个。"""
        today = _today()
        out = {}
        for slot in s.schedule.slots:
            last, at = self.svc.store.kv_get(f"schedule:sent:{slot.name}")
            rot, _ = self.svc.store.kv_get(f"schedule:rot:{slot.name}", 0)
            out[slot.name] = {"sent_today": last == today, "last_date": last or "", "last_at": at, "rotation": rot}
        refreshed, at = self.svc.store.kv_get("schedule:refreshed")
        return {"slots": out, "refreshed_at": at}
