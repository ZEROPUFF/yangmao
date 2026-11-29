from ...integrations.convert import convert_one
from ..context import LinkLine, Step
from ..text import extract_links, split_main_filler


class ConvertLinks(Step):
    """提取正文链接，分成主品 / 凑单两组，逐个转成自己的推广链接。"""

    name = "convert_links"

    async def run(self, ctx, svc):
        s, raw = ctx.settings, ctx.item.text
        found = extract_links(raw)
        main, filler, marker_pos = split_main_filler(raw, found)
        max_links = max(1, s.max_links_per_post or 3)
        ctx.link_count = len(found)
        ctx.main_links = [LinkLine(u, await convert_one(svc.http, s, u)) for u in main[:max_links]]
        ctx.filler_links = [LinkLine(u, await convert_one(svc.http, s, u)) for u in filler[:max_links]]
        ctx.prose_raw = raw[:marker_pos] if marker_pos is not None else raw
        return None
