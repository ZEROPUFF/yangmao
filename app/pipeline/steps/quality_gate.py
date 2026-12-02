from ..context import Skip, Step
from ..text import URL_RE, has_actionable, meaningful_chars


class QualityGate(Step):
    """内容质量过滤：纯文字帖（规则不允许时）、内容太单薄的帖子不发。"""

    name = "quality_gate"

    async def run(self, ctx, svc):
        s, item, rule = ctx.settings, ctx.item, ctx.rule
        raw = item.text
        # 原帖的入口全是微信小程序（mp:// 这类，已在整理那步删掉），QQ 群友点不开，不管规则允不允许纯文字都不发
        if ctx.wechat_removed and not has_actionable(raw):
            return Skip(f"{item.ref} 入口只有微信小程序链接（{ctx.wechat_removed} 个），QQ 里用不了，跳过",
                        code="wechat_only")
        allow_text_only = rule.allow_text_only if rule.allow_text_only is not None else not s.filter.skip_no_action
        if not allow_text_only and not has_actionable(raw):
            return Skip(f"{item.ref} 无链接/口令/小程序，纯文字跳过", code="text_only")
        # 原帖就是一张图、文字只有"如图"之类的，不发垃圾消息。
        # 明确允许纯文字的规则（如羊毛），标题本身常常就是全部信息，所以标题也算进去
        counted = (item.title + raw) if rule.allow_text_only else raw
        if not URL_RE.search(raw) and meaningful_chars(counted) < s.filter.min_prose_chars:
            return Skip(f"{item.ref} 内容太单薄（无链接、正文无实质内容），跳过", code="thin")
        return None
