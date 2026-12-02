from dataclasses import replace

from ..context import Step
from ..replace import normalize, strip_noise
from ..text import add_scheme, strip_wechat_links


class Normalize(Step):
    """整理原帖文字，后面的规则匹配、价格识别、AI 审核、排版都用整理后的：
    1. 省掉了 https:// 的电商短链补上（例如「m.tb.cn/h.xxx」），不然认不出是链接、不会转链；
    2. 删掉微信小程序链接（mp://、#小程序://），QQ 里点不开；删完一个能用的入口都没有的，质量过滤那步不发；
    3. 变体写法还原成本字（text_replace.normalize_map，例如 亓→元）；
    4. 删掉正文里的版规、自动提示这类套话（filter.noise.patterns），标题不动。"""

    name = "normalize"

    async def run(self, ctx, svc):
        s, item = ctx.settings, ctx.item
        text, ctx.wechat_removed = strip_wechat_links(add_scheme(item.text))
        text = strip_noise(s, normalize(s, text))
        ctx.item = replace(item, title=normalize(s, item.title), text=text)
        return None
