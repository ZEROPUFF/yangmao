from ...log import log
from ..context import Halt, Step
from .dedupe import record_sent


class SendToGroup(Step):
    """发到目标群。失败就停下，下一轮重试这一条。"""

    name = "send"

    async def run(self, ctx, svc):
        status, resp = await svc.qq.send_post(ctx.settings.group_openid, ctx.text, ctx.images)
        log(f"{ctx.item.ref} 命中「{ctx.rule.name}/{ctx.keyword}」发送结果: HTTP {status} {resp}")
        if status not in (200, 201):
            return Halt(f"{ctx.item.ref} 发送失败，下一轮重试", code="send_failed")
        record_sent(svc.store, ctx)  # 去重要用
        return None
