from ...integrations.convert import convert_one
from ...integrations.landing import apply_landing
from ..context import LinkLine, Step
from ..text import extract_links


class ConvertLinks(Step):
    """提取正文链接（按原文顺序，店铺首页链接不要），逐个转成自己的推广链接。
    链接是什么商品、放在哪里，由后面的排版决定，这里不分主品 / 凑单。"""

    name = "convert_links"

    async def run(self, ctx, svc):
        s = ctx.settings
        found = [u for u, is_shop in extract_links(ctx.item.text) if not is_shop]
        ctx.link_count = len(found)
        max_links = max(1, s.convert.max_links or 5)
        ref = f"{ctx.item.ref}「{ctx.item.title[:24]}」"   # 日志里看得出是哪条线报、哪个商品
        use_landing = ctx.for_reply or s.convert.taobao.landing.where == "all"
        for u in found[:max_links]:
            conv = await convert_one(svc.http, s, u, ref)
            if use_landing:
                await apply_landing(svc.http, s, conv, ref)
            ctx.links[u] = LinkLine(u, conv)
        return None
