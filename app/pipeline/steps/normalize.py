from dataclasses import replace

from ..context import Step
from ..replace import normalize


class Normalize(Step):
    """把原帖里的变体写法还原成本字（见 config.json 的 text_replace.normalize_map），
    后面的规则匹配、价格识别、AI 审核都按本字处理。"""

    name = "normalize"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        ctx.item = replace(item, title=normalize(s, item.title), text=normalize(s, item.text))
        return None
