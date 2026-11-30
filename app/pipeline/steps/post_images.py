from dataclasses import replace

from ...log import log
from ..context import Step


class PostImages(Step):
    """取原帖里的图片（见 config.json 的 post_images）。放在 AI 审核之后，
    只给要发出去的线报多请求一次原帖页面。取图失败不影响发送，只是少了图。"""

    name = "post_images"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        if not (s.send.images and s.send.post_images):
            return None
        src = (getattr(svc, "sources", None) or {}).get(item.source)
        if src is None:
            return None
        try:
            images = await src.fetch_images(svc, item)
        except Exception as e:  # noqa: BLE001
            log(f"{item.ref} 取原帖图片失败（照常发送）: {type(e).__name__}: {e}")
            return None
        ctx.item = replace(item, images=images)
        return None
