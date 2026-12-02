from dataclasses import replace

from ...integrations.convert import platform_of
from ...integrations.taobao import convert_tb
from ...log import log
from ..attribution import SCAN_RE, find_search_code, has_entry, platform_ready, remove_values, strip_not_ours
from ..context import Skip, Step
from ..text import TKL_TEXT_RE, strip_wechat_links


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
    """原帖淘口令 → 自己的淘口令；换不了返回 None。"""
    try:
        _, mine, _, _ = await convert_tb(svc.http, s, tkl)
        return mine or None
    except Exception as e:  # noqa: BLE001
        log(f"{ref} 原帖口令 {tkl} 换不成自己的，去掉: {e}")
        return None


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
                mine = await own_tkl(svc, s, t, ref)
                if mine:
                    text = text.replace(t, mine)
                else:
                    bad.append(t)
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
