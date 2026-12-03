from ..context import Skip, Step
from .dedupe import record_sent


def is_urgent(settings, ctx):
    """时效性强的（大类在 urgent_categories 里，或标题里有 urgent_keywords）不进汇总，直接实时发。"""
    cfg = settings.send.digest
    if (ctx.goods or {}).get("main") in cfg.urgent_categories:
        return True
    title = ctx.item.title or ""
    return any(w and w in title for w in cfg.urgent_keywords)


class Enqueue(Step):
    """汇总模式：不急的线报先攒着（存进 data.db 的 digest 表，给一个编号），定时发汇总；后面的转链、排版、发送都不做，
    等群友 @机器人 发编号时再做（见 app/digest.py）。实时模式、或者这条时效性强，就继续往下走、马上发。
    放在取原帖正文之后：攒起来的是原帖正文，来要的时候才能排出完整的步骤。"""

    name = "enqueue"

    async def run(self, ctx, svc):
        s = ctx.settings
        if s.send.mode != "digest" or ctx.price_urgent or is_urgent(s, ctx) or not s.qq.group_openid:
            return None
        if s.qq.full_groups:
            # 有直发群：发报群这边进汇总，但还要往下转链、排版，发给直发群；到发送那步再攒进汇总
            ctx.to_digest = True
            return None
        code = add_to_digest(svc, ctx)
        return Skip(f"{ctx.item.ref}「{ctx.item.title[:30]}」进汇总，编号 {code}", code="queued")


def add_to_digest(svc, ctx):
    """攒进汇总，返回编号。"""
    item, g = ctx.item, ctx.goods or {}
    code = svc.store.add_digest({
        "source": item.source, "source_id": item.source_id, "title": item.title, "text": item.text,
        "url": item.url, "images": item.images, "rule": ctx.rule.name, "label": ctx.rule.display_label,
        "goods_main": g.get("main"), "goods_sub": g.get("sub"), "price": g.get("price"), "per_unit": g.get("per_unit"),
    })
    ctx.digest_code = code
    record_sent(svc.store, ctx)   # 去重要用：之后标题相似的不再攒
    return code
