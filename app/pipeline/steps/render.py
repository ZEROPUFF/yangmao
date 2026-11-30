from ..compose import render_ai_body, render_inline
from ..context import Step
from ..replace import obfuscate


class Render(Step):
    """组装最终消息：标题行 + 正文。
    正文：AI 排版合格就用 AI 的，否则按原文顺序排（链接在原位置换成转链结果）。
    配图：原帖有图用原帖的图，没有就按链接顺序用转链拿到的商品图。
    标题和正文文字按 text_replace.obfuscate_map 替换，链接行和口令行不动。"""

    name = "render"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        label = "合集" if ctx.is_roundup else ctx.rule.display_label
        if ctx.ai_body:
            body = render_ai_body(s, ctx.ai_body, ctx.ai_tokens, ctx.links)
        else:
            body = render_inline(s, item.text, item.title, ctx.links)
        ctx.text = "\n".join([obfuscate(s, f"【{label}】{item.title}"), *body])

        if item.images:
            images = list(dict.fromkeys(item.images))
        else:
            images = list(dict.fromkeys(l.conv.image for l in ctx.links.values() if l.conv.image))
        ctx.images = images[: max(1, s.max_images_per_post or 3)] if s.enable_image else []
        return None
