"""流水线执行器。改处理顺序、加减步骤只需要改 DEFAULT_STEPS。"""

from dataclasses import dataclass

from ..log import log
from .context import Halt, PostContext, Skip
from .steps import (
    AIReview, ConvertLinks, Dedupe, Layout, MatchRules, Normalize, QualityGate, Render, RequireTarget, Roundup,
    SendToGroup,
)

DEFAULT_STEPS = [
    Normalize(),      # 变体写法还原成本字（亓→元 等）
    MatchRules(),     # 规则匹配，决定发不发、用什么标签
    RequireTarget(),  # 目标群还没捕获就先停
    QualityGate(),    # 纯文字、太单薄的不发
    Dedupe(),         # 和最近发过的标题相似就不发
    AIReview(),       # AI 审核（按规则开关；放在转链前，被拒的不浪费转链调用）
    ConvertLinks(),   # 转链 + 商品图
    Roundup(),        # 合集判定
    Layout(),         # 正文排版（AI 或规则清洗）
    Render(),         # 组装消息
    SendToGroup(),    # 发送
]


@dataclass
class Outcome:
    kind: str          # "sent" / "skipped" / "halted"
    reason: str = ""


class Pipeline:
    def __init__(self, steps=None):
        self.steps = list(steps or DEFAULT_STEPS)

    async def process(self, item, svc, settings=None):
        ctx = PostContext(item=item, settings=settings or svc.config.get())
        for step in self.steps:
            result = await step.run(ctx, svc)
            if isinstance(result, Skip):
                if not result.quiet:
                    log(result.reason)
                return Outcome("skipped", result.reason)
            if isinstance(result, Halt):
                log(result.reason)
                return Outcome("halted", result.reason)
        return Outcome("sent")
