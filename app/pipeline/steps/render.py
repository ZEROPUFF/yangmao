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
    """组装最终消息。主产品在前（链接/口令），凑单推荐在后单独成段。
    配图：原帖有图用原帖的图，没有就用主产品转链拿到的商品图（凑单品的图不用，免得误以为那是主产品）。
    标题和正文按 text_replace.obfuscate_map 替换文字。"""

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
        # 原帖有图就用原帖的图（截图、二维码、多角度商品图都在里面）；没有再用转链拿到的商品主图。
        # 两边不混用：同一个商品的两张不同地址的图会看起来重复
        if ctx.item.images:
            images = list(dict.fromkeys(ctx.item.images))
        ctx.images = images[: max(1, s.max_images_per_post or 3)] if s.enable_image else []
        return None
