from ...integrations.ai import chat, get_profile
from ...log import log
from ..classify import AI_PROMPT, UNKNOWN, classify_by_keywords, parse_ai_answer, parse_price
from ..context import Skip, Step


class Classify(Step):
    """商品分类和价格，记进处理记录（统计面板用）。只给要发出去的线报做，放在 AI 审核之后。
    关键词表认不出才问 AI；AI 出错或回答不合格就记「未分类」，不影响发送。"""

    name = "classify"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        cfg = s.classify
        if not cfg.enabled:
            return None
        price, per_unit = parse_price(item.title)
        found, by = classify_by_keywords(item.title), "关键词"
        if found is None and cfg.ai:
            by = "AI"
            try:
                out = await chat(svc.http, get_profile(s, cfg.ai_profile),
                                 [{"role": "system", "content": AI_PROMPT}, {"role": "user", "content": item.title[:120]}],
                                 temperature=0)
                found = parse_ai_answer(out)
                if found is None:
                    log(f"{item.ref} 商品分类：AI 回答格式不对「{(out or '')[:30]}」，记为未分类")
            except Exception as e:  # noqa: BLE001
                log(f"{item.ref} 商品分类：AI 出错，记为未分类: {type(e).__name__}: {e}")
        main, sub = found or (UNKNOWN, UNKNOWN)
        ctx.goods = {"main": main, "sub": sub, "price": price, "per_unit": per_unit, "by": by if found else ""}
        if cfg.whitelist and main not in cfg.whitelist:
            return Skip(f"{item.ref}「{item.title[:30]}」大类「{main}」不在白名单，不发", code="category_off")
        return None
