from ...integrations.ai import chat, get_profile
from ...log import log
from ..compose import check_ai_body, tokenize
from ..context import Step


class Layout(Step):
    """AI 排版：把原文全文（链接和口令换成占位符）交给 AI 整理，结果校验合格才用。
    主接口出错、超时或结果不合格时，配了兜底接口（ai_layout.fallback_profile）就用它再排一次。
    都不行时 ctx.ai_body 留空，组装消息时按原文顺序排。
    用哪套 AI 接口、排版要求是什么，见 config.json 的 ai_layout。"""

    name = "layout"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        if not s.enable_ai_layout:
            return None
        tokenized, tokens = tokenize(item.text, ctx.links)
        if len(tokenized.strip()) < 10:
            return None
        messages = [
            {"role": "system", "content": s.ai_layout.prompt},
            {"role": "user", "content": f"标题：{item.title}\n原文：{tokenized[:1500]}"},
        ]
        names = [s.ai_layout.profile]
        fallback = s.ai_layout.fallback_profile.strip()
        if fallback and fallback != s.ai_layout.profile:
            names.append(fallback)

        for i, name in enumerate(names):
            nxt = "，换兜底接口「" + names[i + 1] + "」" if i + 1 < len(names) else "，用程序排版"
            try:
                out = await chat(svc.http, get_profile(s, name), messages)
            except Exception as e:  # noqa: BLE001
                log(f"{item.ref} AI 排版失败（接口「{name}」{nxt}）: {type(e).__name__}: {e}")
                continue
            body, why = check_ai_body(out, tokens, item.title + "\n" + tokenized)
            if body is None:
                log(f"{item.ref} AI 排版结果不合格（接口「{name}」{nxt}）：{why}")
                continue
            ctx.ai_body, ctx.ai_tokens = body, tokens
            log(f"{item.ref} AI 排版已应用" + (f"（兜底接口「{name}」）" if i else ""))
            return None
        return None
