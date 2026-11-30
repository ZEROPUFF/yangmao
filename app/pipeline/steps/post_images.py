from dataclasses import replace

from ...log import log
from ..context import Step
from ..replace import normalize, strip_noise
from ..text import add_scheme


class PostImages(Step):
    """取原帖详情：正文和图片。放在 AI 审核之后，只给要发出去的线报多请求一次原帖页面。

    - 正文：列表接口给的正文没有换行，链接会和下一行粘在一起（u.jd.com/mazjpJo + pidan经典猫砂 →
      u.jd.com/mazjpJopidan），转链和排版都会出错。原帖页面里拿到了正文就换成它（同样做变体还原和正文清理）；
    - 图片：开了配图和「用原帖里的图」才用（见 config.json 的 send.images / send.post_images）。
    取原帖失败不影响发送：沿用列表接口的正文，只是少了图。"""

    name = "post_images"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        src = (getattr(svc, "sources", None) or {}).get(item.source)
        if src is None:
            return None
        try:
            text, images = await src.fetch_detail(svc, item)
        except Exception as e:  # noqa: BLE001
            log(f"{item.ref} 取原帖失败（用列表里的正文照常发送）: {type(e).__name__}: {e}")
            return None
        changes = {}
        if text and text.strip():
            changes["text"] = strip_noise(s, normalize(s, add_scheme(text)))
        if s.send.images and s.send.post_images:
            changes["images"] = images
        if changes:
            ctx.item = replace(item, **changes)
        return None
