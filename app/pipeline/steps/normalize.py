from dataclasses import replace

from ..context import Step
from ..replace import normalize, strip_noise
from ..text import add_scheme


class Normalize(Step):
    """整理原帖文字，后面的规则匹配、价格识别、AI 审核、排版都用整理后的：
    1. 省掉了 https:// 的电商短链补上（例如「m.tb.cn/h.xxx」），不然认不出是链接、不会转链；
    2. 变体写法还原成本字（text_replace.normalize_map，例如 亓→元）；
    3. 删掉正文里的版规、自动提示这类套话（noise_filter.patterns），标题不动。"""

    name = "normalize"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        text = strip_noise(s, normalize(s, add_scheme(item.text)))
        ctx.item = replace(item, title=normalize(s, item.title), text=text)
        return None
