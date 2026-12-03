import asyncio

from ...integrations.images import fit, image_size
from ..compose import mark_inline_steps, render_ai_body, render_inline, rows_to_text, to_markdown
from ..context import Step
from ...integrations.convert import Conversion
from ...wechat import tkl_line
from ..context import LinkLine
from ..replace import obfuscate
from ..unitprice import with_unit_price


def _wechat_conv(conv):
    """微信版用的转链结果：落地页链接保留；淘宝其他情况只留淘口令一行，其他平台不变。"""
    if conv.landing and conv.url:
        return conv
    token = (conv.page or {}).get("token")
    if token:
        return Conversion(drop_link=True, extra=tkl_line(token), image=conv.image, is_item=conv.is_item)
    return conv


class Render(Step):
    """组装最终消息：标题行 + 正文 + 配图。
    正文：AI 排版合格就用 AI 的，否则按原文顺序排（链接在原位置换成转链结果）。
    操作步骤（领券、加购、下单……）统一编号 ①②③、加粗、顶格，步骤之间空一行。
    配图：原帖有图用原帖的图，没有就按链接顺序用转链拿到的商品图。
    同时生成两种格式：ctx.text（纯文字，经典发送和记录用）和 ctx.markdown（Markdown 发送用）。
    标题和正文文字按 text_replace.obfuscate_map 替换，链接行和口令行不动。"""

    name = "render"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        label = "合集" if ctx.is_roundup else ctx.rule.display_label
        title = with_unit_price(item.title) if s.send.unit_price else item.title
        title_line = obfuscate(s, f"【{label}】{title}")
        if ctx.ai_body:
            rows = render_ai_body(s, ctx.ai_body, ctx.ai_tokens, ctx.links)
        else:
            rows = mark_inline_steps(render_inline(s, item.text, item.title, ctx.links))
        # 价格判定：有档次（best / near / good）就在正文末尾加一行
        verdict_rows = [("text", f"价格判定：{ctx.price_label}（近90天）")] if ctx.price_verdict else []
        rows = list(rows) + verdict_rows
        ctx.text = "\n".join([title_line, rows_to_text(rows)]).rstrip()
        if s.wechat.enabled:
            # 微信版：同样的正文，淘宝链接 / 落地页换成淘口令
            wl = {u: LinkLine(ll.original, _wechat_conv(ll.conv)) for u, ll in ctx.links.items()}
            if ctx.ai_body:
                wrows = render_ai_body(s, ctx.ai_body, ctx.ai_tokens, wl)
            else:
                wrows = mark_inline_steps(render_inline(s, item.text, item.title, wl))
            wrows = list(wrows) + verdict_rows
            ctx.wechat_text = "\n".join([title_line, rows_to_text(wrows)]).rstrip()

        if item.images:
            images = list(dict.fromkeys(item.images))
        else:
            images = list(dict.fromkeys(l.conv.image for l in ctx.links.values() if l.conv.image))
        snd = s.send
        ctx.images = images[: max(1, snd.max_images or 3)] if snd.images else []

        if snd.format == "markdown":
            sizes = await asyncio.gather(*(image_size(svc.http, u) for u in ctx.images)) if ctx.images else []
            shown = [(u, *fit(sz, snd.md_image_width, snd.md_image_max_height)) for u, sz in zip(ctx.images, sizes)]
            ctx.markdown = to_markdown(title_line, rows, shown)
        return None
