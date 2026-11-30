from ..context import Skip, Step


class Roundup(Step):
    """合集帖判定：一帖塞了多个链接、且没有一个是真单品（多为活动会场链接拼盘）。
    合集开关关闭时直接跳过；放在 AI 排版之前，跳过的帖子不浪费 AI 调用。"""

    name = "roundup"

    async def run(self, ctx, svc):
        s = ctx.settings
        has_product = any(l.conv.is_item for l in ctx.main_links + ctx.filler_links)
        ctx.is_roundup = ctx.link_count >= (s.roundup_min_links or 3) and not has_product
        if ctx.is_roundup and not s.enable_roundup:
            return Skip(f"{ctx.item.ref} 是合集帖且合集开关关闭，跳过", code="roundup")
        return None
