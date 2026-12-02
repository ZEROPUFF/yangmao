"""汇总模式：定时发汇总，群友 @机器人 发编号时回复这一条的步骤和链接。

- 攒线报：流水线的 Enqueue 步骤（pipeline/steps/enqueue.py），存在 data.db 的 digest 表，每条一个编号（A01…）；
- 发汇总：DigestSender 每 30 秒看一次，到了整点对齐的时间（例如 :00、:30）就把攒着的发成一条，按商品类别分组；
  切回实时模式时，攒着的也会马上发出去；
- 取链接：群里 @机器人 发编号，这时才转链、排版（结果缓存，第二个人再要直接回复）。
  转链失败就用原链接，排版超时就发原文，不会让人干等。回复是「被动回复」，带着群友那条消息的 msg_id。
"""

import asyncio
import re
import time
from collections import OrderedDict
from datetime import datetime
from types import SimpleNamespace

from .log import log
from .qq.api import explain
from .pipeline.classify import UNKNOWN, bare_price_match
from .pipeline.compose import md_escape
from .pipeline.context import PostContext, Skip
from .pipeline.replace import obfuscate
from .pipeline.steps import ConvertLinks, Layout, OwnLinksOnly, Render, Roundup
from .pipeline.unitprice import price_with_unit
from .sources.base import Item

CODE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z])\s*0*(\d{1,2})(?!\d)")
REPLY_TIMEOUT = 90       # 转链 + 排版最多等多久，超时就发原文
REPLY_CACHE_SECONDS = 2 * 3600
ACK_AFTER = 2            # 取链接超过几秒还没好，先回一句「正在取链接」


# ---------------- 发汇总 ----------------

def window_start(now, minutes):
    """now 所在的那个时间段的开始（按当天 0 点起每 minutes 分钟对齐）。"""
    t = datetime.fromtimestamp(now)
    midnight = datetime(t.year, t.month, t.day).timestamp()
    return midnight + ((now - midnight) // (minutes * 60)) * minutes * 60


def _price_text(r):
    if r.get("price") is None:
        return ""
    return f"{r['price']:g}元" + ("/件" if r.get("per_unit") else "")


def _short_title(title, n=28):
    """标题去掉末尾的价格（价格单独写在后面），太长截断。"""
    title = title or ""
    t = re.sub(r"\s*\d+(?:\.\d+)?\s*元.*$", "", title).strip()
    if t == title.strip():
        m = bare_price_match(title)   # 「…4.5斤5.99」这种没写「元」的
        if m:
            t = title[:m.start()].strip()
    t = t or title
    return t if len(t) <= n else t[: n - 1] + "…"


# 汇总里每个大类前面的图标，没列出的用 📦
CATEGORY_ICONS = {
    "羊毛福利": "🧧", "纸品": "🧻", "个护": "🪥", "美妆护肤": "💄", "洗衣清洁": "🧺", "图书": "📚", "家居日用": "🏠",
    "母婴": "🍼", "宠物": "🐾", "医药保健": "💊", "零食": "🍪", "乳品饮料": "🥛", "粮油调味": "🍚", "速食冻品": "🥟",
    "数码": "🔌", "生鲜果蔬": "🥬", "餐饮外卖": "☕",
}
RULE = "━━━━━━━━━━━━"
def code_badge(code):
    """编号的显示：【A07】。Markdown 里再加粗。"""
    return f"【{code}】"


def compose_digest(s, rows, start, end):
    """攒着的线报 → (纯文字, Markdown)。按大类分组，条数多的类在前；每条一行「编号 标题 价格」。
    Markdown 版：大标题（#）、每类一行加粗带图标、价格加粗；纯文字版用分隔线和【】把标题框起来。"""
    cfg = s.send.digest
    groups = OrderedDict()
    for r in rows:
        groups.setdefault(r.get("goods_main") or UNKNOWN, []).append(r)
    order = sorted(groups.items(), key=lambda kv: (kv[0] == UNKNOWN, -len(kv[1])))
    span = f"{datetime.fromtimestamp(start):%H:%M}–{datetime.fromtimestamp(end):%H:%M}"
    title = obfuscate(s, f"线报汇总 {span}")
    text = [RULE, f"📢【{title}】共 {len(rows)} 条", RULE]
    first = rows[0]["code"]
    md = [f"# 📢 {md_escape(title)}", f"共 **{len(rows)}** 条 · 想要哪条 @我 发编号，例如 **{first}**"]
    shown = 0
    for main, items in order:
        name = "其他" if main == UNKNOWN else main
        icon = CATEGORY_ICONS.get(main, "📦")
        text += ["", f"{icon}【{name}】{len(items)} 条"]
        md += ["", f"**{icon} {md_escape(name)} · {len(items)} 条**"]
        for r in items:
            if shown >= cfg.max_lines:
                break
            shown += 1
            name_part = obfuscate(s, _short_title(r["title"]))
            price = _price_text(r)
            if s.send.unit_price:
                price = price_with_unit(price, r["title"])
            price = obfuscate(s, price) if price else ""
            badge = code_badge(r["code"])
            text.append(f"{badge} {name_part} {price}".rstrip())
            md.append(f"**{badge}** {md_escape(name_part)}" + (f" **{md_escape(price)}**" if price else ""))
    if shown < len(rows):
        more = f"……还有 {len(rows) - shown} 条，@我 发编号也能取"
        text += ["", more]
        md += ["", md_escape(more)]
    if cfg.footer.strip():
        foot = cfg.footer.replace("{code}", rows[0]["code"])
        text += ["", RULE, foot]
        md += ["", "***", md_escape(foot)]
    return "\n".join(text), "\n".join(md)


async def send_digest(svc, rows, start, end):
    """发一条汇总，成功返回 True。Markdown 失败自动改发纯文字。微信版在后台另外出一份（带链接）。"""
    s = svc.config.get()
    if s.wechat.enabled and s.wechat.digest:
        from .schedule import wechat_digest   # schedule 引用了本模块，放这里避免循环导入
        task = asyncio.create_task(wechat_digest(svc, s, list(rows), start, end))
        _bg.add(task)
        task.add_done_callback(_bg.discard)
    gid = s.qq.group_openid
    if not gid:
        log("汇总：还没捕获发线报的群，先不发")
        return False
    text, md = compose_digest(s, rows, start, end)
    status, resp = await svc.qq.send_markdown(gid, md)
    if status not in (200, 201):
        log(f"汇总 Markdown 发送失败 HTTP {status} {str(resp)[:200]}，改发纯文字")
        status, resp = await svc.qq.send_text(gid, text)
    log(f"汇总（{len(rows)} 条，{rows[0]['code']}–{rows[-1]['code']}）发到群 {gid[:10]}… 结果: HTTP {status} "
        f"{str(resp)[:200]}{'' if status in (200, 201) else explain(resp)}")
    if status in (200, 201):
        svc.store.mark_digest_sent([r["id"] for r in rows])
        return True
    return False


class DigestSender:
    def __init__(self, svc):
        self.svc = svc
        self.last_window = window_start(time.time(), svc.config.get().send.digest.interval_minutes)
        self.retry_after = 0
        self._lock = asyncio.Lock()

    async def send_now(self):
        """管理台「立即发一次汇总」。返回 (成功?, 条数)。"""
        async with self._lock:
            rows = self.svc.store.pending_digest()
            if not rows:
                return False, 0
            ok = await send_digest(self.svc, rows, rows[0]["created_at"], time.time())
            return ok, len(rows)

    async def tick(self):
        s = self.svc.config.get()
        now = time.time()
        if now < self.retry_after:
            return
        win = window_start(now, s.send.digest.interval_minutes)
        if s.send.mode == "digest" and win <= self.last_window:
            return
        async with self._lock:
            rows = self.svc.store.pending_digest()
            if not rows:
                self.last_window = win
                return
            if s.send.mode == "digest":
                start, end = min(self.last_window, rows[0]["created_at"]), win
            else:   # 刚切回实时模式：把攒着的一次发掉
                start, end = rows[0]["created_at"], now
            if await send_digest(self.svc, rows, start, end):
                self.last_window = win
            else:
                self.retry_after = now + 300   # 发失败 5 分钟后再试，免得一直刷日志

    async def run(self):
        while True:
            try:
                await self.tick()
            except Exception as e:  # noqa: BLE001
                log(f"汇总出错: {type(e).__name__}: {e}")
            await asyncio.sleep(30)


# ---------------- @机器人 取链接 ----------------

_locks = {}
_bg = set()   # 后台任务（微信版汇总）的引用，防止被垃圾回收


def parse_code(content):
    # 群友可能直接复制汇总里的 🅰️0️⃣7️⃣，先还原成 A07
    content = (content or "").replace("🅰", "A").replace("🅱", "B").replace("\ufe0f", "").replace("\u20e3", "")
    m = CODE_RE.search(content)
    if not m:
        return None
    return f"{m.group(1).upper()}{int(m.group(2)):02d}"


UNAVAILABLE = "这条现在取不到自己的链接（转链失败或已失效），先看看别的吧"


async def build_reply(svc, row):
    """这一条转链、排版，返回 (纯文字, Markdown, 成没成)。
    只发自己的推广：转链失败的链接去掉，全失败了、出错或超时就回复「取不到」，不发原文（原文里是别人的链接）。"""
    s = svc.config.get()
    item = Item(source=row["source"], source_id=row["source_id"], title=row["title"], text=row["text"] or "",
                cursor="", url=row["url"], images=row["images"])
    rule = next((r for r in s.rules if r.name == row["rule"]), None) or SimpleNamespace(
        name=row["rule"], display_label=row["label"] or row["rule"])
    ctx = PostContext(item=item, settings=s, rule=rule, for_reply=True)
    try:
        async def run():
            for step in (ConvertLinks(), OwnLinksOnly(), Roundup(), Layout(), Render()):
                result = await step.run(ctx, svc)
                if isinstance(result, Skip) and not isinstance(step, Roundup):
                    log(result.reason)
                    return False   # 合集开关关了也照样回复（人家主动来要的）；没有自己的链接就不回原文
            return True
        ok = await asyncio.wait_for(run(), REPLY_TIMEOUT)
    except Exception as e:  # noqa: BLE001
        log(f"{item.ref} 取链接时转链 / 排版出错: {type(e).__name__}: {e}")
        ok = False
    if not ok or not ctx.text:
        return UNAVAILABLE, "", False
    return ctx.text, ctx.markdown, True


async def handle_at_message(svc, d):
    """群里有人 @机器人。内容里有编号就回复那一条；没有就回复用法。"""
    gid, msg_id = d.get("group_openid", ""), d.get("id", "")
    content = (d.get("content") or "").strip()
    if not gid or not msg_id:
        return
    s = svc.config.get()
    cfg = s.send.digest
    code = parse_code(content)
    seq = 1

    async def reply(text, md=""):
        nonlocal seq
        if md:
            status, resp = await svc.qq.reply_markdown(gid, msg_id, seq, md)
            seq += 1
            if status in (200, 201):
                return status
            log(f"回复 Markdown 失败 HTTP {status} {str(resp)[:200]}，改发纯文字")
        status, resp = await svc.qq.reply_text(gid, msg_id, seq, text)
        seq += 1
        if status not in (200, 201):
            log(f"回复失败 HTTP {status} {str(resp)[:200]}")
        return status

    if not code:
        await reply(f"发编号就能拿到步骤和链接，例如：@我 A07\n编号在汇总里，{cfg.keep_hours} 小时内有效。")
        log(f"群里 @机器人「{content[:30]}」，没有编号，回复了用法")
        return
    row = svc.store.find_digest(code, time.time() - cfg.keep_hours * 3600)
    if not row:
        await reply(f"没找到 {code}，可能编号写错了，或者已经超过 {cfg.keep_hours} 小时。")
        log(f"群里要 {code}，没找到")
        return
    svc.store.count_digest_request(row["id"])
    lock = _locks.setdefault(row["id"], asyncio.Lock())
    if lock.locked():   # 别人刚要过、还在转链，这位也先回一句
        await reply(f"{code} 正在取链接，稍等几秒～")
    async with lock:   # 好几个人同时要同一条，只转一次链
        fresh = svc.store.find_digest(code, time.time() - cfg.keep_hours * 3600) or row
        if fresh.get("reply_text") and time.time() - (fresh.get("reply_at") or 0) < REPLY_CACHE_SECONDS:
            text, md = fresh["reply_text"], fresh["reply_md"] or ""
            cached = True
        else:
            # 转链 + 排版要几秒到十几秒：ACK_AFTER 秒还没好就先回一句，让人知道机器人收到了
            task = asyncio.create_task(build_reply(svc, row))
            done, _ = await asyncio.wait({task}, timeout=ACK_AFTER)
            if not done:
                await reply(f"{code} 正在取链接，稍等几秒～")
            text, md, ok = await task
            if ok:   # 取不到的不缓存，下一个人来要时再试
                svc.store.save_digest_reply(row["id"], text, md)
            cached = False
    status = await reply(f"{code}\n{text}", f"`{code}`\n{md}" if md else "")
    log(f"群里要 {code}「{row['title'][:24]}」，回复 HTTP {status}" + ("（用的缓存）" if cached else ""))
