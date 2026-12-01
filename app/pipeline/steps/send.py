from ...log import log
from ...qq.api import explain
from ..context import Halt, Step
from .dedupe import record_sent


class SendToGroup(Step):
    """发到目标群。Markdown 格式发送失败时自动改用经典格式再发一次；都失败就停下，下一轮重试这一条。"""

    name = "send"

    async def run(self, ctx, svc):
        gid, ref = ctx.settings.qq.group_openid, ctx.item.ref
        status, resp = None, None
        if ctx.markdown:
            status, resp = await svc.qq.send_markdown(gid, ctx.markdown)
            if status not in (200, 201):
                log(f"{ref} Markdown 发送失败 HTTP {status} {str(resp)[:200]}，改用经典格式")
                status = None
        if status is None:
            status, resp = await svc.qq.send_post(gid, ctx.text, ctx.images)
        log(f"{ref} 命中「{ctx.rule.name}/{ctx.keyword}」发送结果: HTTP {status} {resp}"
            + ("" if status in (200, 201) else explain(resp)))
        if status not in (200, 201):
            return Halt(f"{ref} 发送失败，下一轮重试", code="send_failed")
        record_sent(svc.store, ctx)  # 去重要用
        return None
