from ..context import Skip, Step
from ..rules import match_rules


class MatchRules(Step):
    """按 config.json 的 rules 匹配；一条都不命中就不发。"""

    name = "match_rules"

    async def run(self, ctx, svc):
        ctx.rule, ctx.keyword = match_rules(ctx.settings.rules, ctx.item)
        if ctx.rule is None:
            return Skip("未命中任何规则", quiet=True, code="no_rule")
        return None
