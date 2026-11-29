from ..context import Skip, Step
from ..text import URL_RE, has_actionable, meaningful_chars


class QualityGate(Step):
    """内容质量过滤：纯文字帖、内容太单薄的帖子不发。"""

    name = "quality_gate"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        raw = item.text
        if s.skip_no_action and not has_actionable(raw):
            return Skip(f"{item.ref} 无链接/口令/小程序，纯文字跳过")
        # 原帖就是一张图、文字只有"如图"之类的，不发垃圾消息
        if not URL_RE.search(raw) and meaningful_chars(raw) < s.min_prose_chars:
            return Skip(f"{item.ref} 内容太单薄（无链接、正文无实质内容），跳过")
        return None
