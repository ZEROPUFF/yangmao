from ..context import Step
from ..replace import obfuscate


def link_lines(links, images=None):
    """把转链结果变成消息行；传入 images 列表时顺便收集商品图。"""
    lines = []
    for l in links:
        if not l.conv.drop_link:
            lines.append(l.conv.url or l.original)
        if l.conv.extra:
            lines.append(l.conv.extra)
        if images is not None and l.conv.image and l.conv.image not in images:
            images.append(l.conv.image)
    return lines


class Render(Step):
    """组装最终消息。主产品在前（链接/口令 + 主图），凑单推荐在后单独成段、不配图——
    凑单品的图混进来会让人误以为那才是主产品。最后按 text_replace.obfuscate_map 替换文字。"""

    name = "render"

    async def run(self, ctx, svc):
        s = ctx.settings
        label = "合集" if ctx.is_roundup else ctx.rule.display_label
        images = []
        main_lines = link_lines(ctx.main_links, images)
        filler_lines = link_lines(ctx.filler_links)

        # 文字替换只作用于标题和正文；链接行、口令行整行原样，避免口令失效
        lines = [obfuscate(s, f"【{label}】{ctx.item.title}")]
        if ctx.prose:
            lines.append(obfuscate(s, ctx.prose))
        lines.extend(main_lines)
        if filler_lines:
            if not ctx.is_roundup:
                lines.append("凑单推荐：")
            lines.extend(filler_lines)

        ctx.text = "\n".join(lines)
        ctx.images = images[: max(1, s.max_images_per_post or 3)] if s.enable_image else []
        return None
