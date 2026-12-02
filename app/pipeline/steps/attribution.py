import asyncio
import re
from dataclasses import replace

from ...integrations.convert import Conversion, platform_of
from ...integrations.landing import landing_ready, make_landing
from ...integrations.qrcode import any_has_qr
from ...integrations.resolve import resolve
from ...integrations.taobao import convert_tb
from ...log import log
from ..attribution import (SCAN_RE, allowed_domain, find_search_code, has_entry, is_bank, platform_ready, remove_values,
                           strip_not_ours)
from ..context import LinkLine, Skip, Step
from ..text import TKL_TEXT_RE, URL_RE, strip_wechat_links


RESOLVE_MAX = 8   # 一条线报最多还原几个中转链接


async def qr_reason(svc, cfg, item, text):
    """带二维码的不发（filter.own.block_qr）：正文提到扫码，或原帖图片里识别出二维码。返回原因，不拦返回空。"""
    if cfg.block_qr == "off":
        return ""
    whole = item.title + "\n" + text
    if cfg.block_qr == "bank" and not is_bank(whole):
        return ""
    kind = "银行类线报" if cfg.block_qr == "bank" else "线报"
    m = SCAN_RE.search(whole)
    if m:
        return f"是{kind}，正文提到「{m.group(0)}」（入口是二维码）"
    http = getattr(svc, "http", None)
    if http is not None and item.images:
        hit = await any_has_qr(http, item.images)
        if hit:
            return f"是{kind}，原帖图片里有二维码（{hit[-40:]}）"
    return ""


async def resolve_relays(svc, s, text, ref):
    """把正文里转不了的中转链接（1.mlj94.com 这类）还原成淘宝 / 京东 / 拼多多网址或淘口令，后面才能换成自己的。
    还原不出的原样留着，下一步当成别人的推广去掉。"""
    http = getattr(svc, "http", None)
    if http is None:
        return text
    urls = [m.group(0).rstrip(".,;:!?)*") for m in URL_RE.finditer(text or "")]
    todo = list(dict.fromkeys(u for u in urls if not platform_of(u) and not allowed_domain(s, u)))[:RESOLVE_MAX]
    if not todo:
        return text
    found = await asyncio.gather(*(resolve(http, u) for u in todo))
    for u, new in zip(todo, found):
        if new:
            text = text.replace(u, new)
            log(f"{ref} 中转链接 {u} 还原成 {new[:60]}")
    return text


class Attribution(Step):
    """转链前去掉别人的推广（设置见 filter.own）。放在取原帖正文之后、进汇总之前：
    原帖正文会把列表里的正文换掉，要在它之后再清一遍；进汇总的线报也是清理过的。"""

    name = "attribution"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        cfg = s.filter.own
        text, n_wx = strip_wechat_links(item.text)   # 原帖正文里可能又带回了小程序链接
        if not cfg.enabled:
            ctx.item = replace(item, text=text)
            return None
        if cfg.search_codes:
            code = find_search_code(item.title + "\n" + text)
            if code:
                return Skip(f"{item.ref}「{item.title[:30]}」带别人的搜索码「{code[:20]}」，跳过", code="search_code")
        why = await qr_reason(svc, cfg, item, text)
        if why:
            return Skip(f"{item.ref}「{item.title[:30]}」{why}，跳过", code="qr_code")
        text = await resolve_relays(svc, s, text, item.ref)
        text, n = strip_not_ours(s, text)
        changes = {"text": text}
        if cfg.scan_no_images and item.images and SCAN_RE.search(item.title + text):
            changes["images"] = []   # 图里多半是别人的码；后面会用转链拿到的商品图
            log(f"{item.ref} 正文提到扫码，不用原帖图片")
        ctx.item = replace(item, **changes)
        ctx.others_removed += n + n_wx
        if n:
            log(f"{item.ref} 去掉了 {n} 个转不成自己的链接 / 口令")
        if ctx.others_removed and not has_entry(text):
            return Skip(f"{item.ref}「{item.title[:30]}」入口全是别人的推广（去掉了 {ctx.others_removed} 个），跳过",
                        code="not_ours")
        return None


async def own_tkl(svc, s, tkl, ref):
    """原帖淘口令 → (自己的淘口令, 落地页数据)；换不了返回 (None, None)。"""
    try:
        _, mine, _, page = await convert_tb(svc.http, s, tkl)
        return (mine or None), page
    except Exception as e:  # noqa: BLE001
        log(f"{ref} 原帖口令 {tkl} 换不成自己的，去掉: {e}")
        return None, None


# 口令旁边的操作说明：换成落地页链接后用不上了
_TKL_WORDS_RE = re.compile(r"(?:长按)?复制(?:这条|此条|整段|下方|本条)?(?:信息|消息|文字)?(?:淘)?(?:口令)?[,，:：]?|"
                           r"(?:后)?打开(?:手机)?(?:淘宝|tb|TB|taobao)(?:app|APP|App)?(?:即可)?(?:领券|下单|购买)?")


def use_landing(s, for_reply):
    lp = s.convert.taobao.landing
    return landing_ready(s) and (for_reply or lp.where == "all")


async def own_tkl_entry(svc, s, tkl, ref, for_reply=False):
    """原帖淘口令换成自己的：开了领券落地页优先给落地页链接，生成不了再给口令。
    返回 (替换成的文字, 落地页链接或 None, Conversion 或 None)；换不了返回 (None, None, None)。"""
    mine, page = await own_tkl(svc, s, tkl, ref)
    if not mine:
        return None, None, None
    if use_landing(s, for_reply):
        url = await make_landing(svc.http, s, page, ref)
        if url:
            extra = f"复制这条淘口令打开淘宝：{mine}" if s.convert.taobao.landing.keep_tpwd else None
            return url, url, Conversion(url=url, extra=extra, page=page, is_item=True)
    return mine, None, None


class OwnLinksOnly(Step):
    """转链后：京东 / 淘宝 / 拼多多链接转链失败的去掉；原帖淘口令换成自己的，换不了的去掉。
    去掉之后一个入口都不剩，这条不发。"""

    name = "own_links_only"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        if not s.filter.own.enabled:
            return None
        failed = [u for u, ll in ctx.links.items() if platform_of(u) and not ll.conv.url]
        for u in failed:
            del ctx.links[u]
        text, n = remove_values(item.text, failed)
        ref = f"{item.ref}「{item.title[:24]}」"
        tkls = list(dict.fromkeys(m.group(0) for m in TKL_TEXT_RE.finditer(text)))
        if tkls and platform_ready(s, "taobao"):
            bad = []
            for t in tkls:
                new, url, conv = await own_tkl_entry(svc, s, t, ref, ctx.for_reply)
                if not new:
                    bad.append(t)
                    continue
                if url:   # 口令换成链接了，这一行里「复制…打开淘宝」这类说明也去掉
                    text = "\n".join(_TKL_WORDS_RE.sub("", ln).strip() if t in ln else ln for ln in text.split("\n"))
                text = text.replace(t, new)
                if url:   # 换成了落地页链接：登记成要发的链接，排版时才会放进消息
                    ctx.links[url] = LinkLine(url, conv)
                    log(f"{ref} 原帖口令换成领券落地页: {url}")
            text, n2 = remove_values(text, bad)
            n += n2
        elif tkls:
            text, n2 = remove_values(text, tkls)
            n += n2
        ctx.item = replace(item, text=text)
        if n:
            ctx.others_removed += n
            log(f"{ref} 转链后去掉了 {n} 个没换成自己的链接 / 口令")
        if ctx.others_removed and not has_entry(text):
            return Skip(f"{ref} 链接都没换成自己的（去掉了 {ctx.others_removed} 个），跳过", code="not_ours")
        return None
