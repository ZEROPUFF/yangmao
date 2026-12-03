from ...log import log
from ...qq.api import explain
from ...wechat import publish_later
from ..context import Halt, Skip, Step
from .dedupe import record_sent
from .enqueue import add_to_digest


async def send_rendered(svc, gid, ctx):
    """把排好的消息发到一个群：Markdown 失败自动改用经典格式。返回 (HTTP 状态, 返回内容)。"""
    status, resp = None, None
    if ctx.markdown:
        status, resp = await svc.qq.send_markdown(gid, ctx.markdown)
        if status not in (200, 201):
            log(f"{ctx.item.ref} 发到群 {gid[:10]}… Markdown 失败 HTTP {status} {str(resp)[:200]}，改用经典格式")
            status = None
    if status is None:
        status, resp = await svc.qq.send_post(gid, ctx.text, ctx.images)
    return status, resp


class SendToGroup(Step):
    """发送。发报群（qq.group_openid）和直发群（qq.full_groups）各发各的，一边失败不影响另一边：
    - 发报群：汇总模式下不急的攒进汇总（编号），其余马上发；发送失败停下，下一轮重试这一条；
    - 直发群：每条马上发；失败只写日志，不重试。重试发报群时，已经发过的直发群不会再发（data.db 的 deliveries 表）。"""

    name = "send"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        ref, src, sid = item.ref, item.source, item.source_id
        label = f"命中「{ctx.rule.name}/{ctx.keyword}」"
        any_ok, publish_failed = False, False

        pub = s.qq.group_openid
        if pub and not ctx.to_digest and not svc.store.delivered(pub, src, sid):
            status, resp = await send_rendered(svc, pub, ctx)
            log(f"{ref} {label} 发报群发送结果: HTTP {status} {resp}" + ("" if status in (200, 201) else explain(resp)))
            if status in (200, 201):
                svc.store.mark_delivered(pub, src, sid)
                ctx.published = True
                any_ok = True
            else:
                publish_failed = True

        for gid in s.qq.full_groups:
            if gid == pub or svc.store.delivered(gid, src, sid):
                continue
            status, resp = await send_rendered(svc, gid, ctx)
            log(f"{ref} 直发群 {gid[:10]}… 发送结果: HTTP {status} {str(resp)[:200]}"
                + ("" if status in (200, 201) else explain(resp)))
            if status in (200, 201):
                svc.store.mark_delivered(gid, src, sid)
                any_ok = True

        # 微信版：马上发的线报存一份（进汇总的放进微信版汇总里）；和 QQ 发没发成功无关，只存一次
        wx = s.wechat
        if wx.enabled and wx.posts and not ctx.to_digest and ctx.wechat_text and not svc.store.delivered("wechat", src, sid):
            svc.store.mark_delivered("wechat", src, sid)
            publish_later(svc, s, "post", item.title, ctx.wechat_text)

        if ctx.to_digest:
            code = add_to_digest(svc, ctx)   # 里面会记去重
            return Skip(f"{ref}「{item.title[:30]}」进汇总，编号 {code}", code="queued")
        if publish_failed:
            # 先不记去重：下一轮重试时去重那步会把它当成发过的拦下
            return Halt(f"{ref} 发报群发送失败，下一轮重试", code="send_failed")
        if not any_ok:
            return Skip(f"{ref} 直发群都没发出去（不重试）", code="send_failed")
        record_sent(svc.store, ctx)  # 去重要用
        return None
