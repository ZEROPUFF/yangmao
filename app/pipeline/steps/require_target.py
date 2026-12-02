from ..context import Halt, Step


class RequireTarget(Step):
    """还没捕获目标群时先停下，不消耗进度，等捕获后再发。放在转链之前，避免白调接口。"""

    name = "require_target"

    async def run(self, ctx, svc):
        q = ctx.settings.qq
        if not q.group_openid and not q.full_groups:
            return Halt("线报命中但还没有发报群和直发群，跳过本轮发送", code="no_target")
        return None
