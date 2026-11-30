from dataclasses import replace

from ..context import Step
from ..replace import normalize, strip_noise


class Normalize(Step):
    """整理原帖文字，后面的规则匹配、价格识别、AI 审核、排版都用整理后的：
    1. 变体写法还原成本字（text_replace.normalize_map，例如 亓→元）；
    2. 删掉正文里的版规、自动提示这类套话（noise_filter.patterns），标题不动。"""

    name = "normalize"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        text = strip_noise(s, normalize(s, item.text))
        ctx.item = replace(item, title=normalize(s, item.title), text=text)
        return None
