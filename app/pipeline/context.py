"""流水线在步骤之间传递的数据，以及步骤的返回信号。"""

from dataclasses import dataclass, field

from ..integrations.convert import Conversion
from ..settings import Rule, Settings
from ..sources.base import Item


@dataclass
class Skip:
    """这条不发，进度照常往前走。quiet=True 时不写日志（例如没命中任何规则）。
    code 是给管理台分类统计用的简短代号，见 OUTCOME_LABELS。"""
    reason: str
    quiet: bool = False
    code: str = "skipped"


@dataclass
class Halt:
    """这一轮先停下，进度不前进，下一轮从这条重试（例如发送失败）。"""
    reason: str
    code: str = "halted"


# 管理台显示用：处理结果代号 → 中文
OUTCOME_LABELS = {
    "sent": "已发送",
    "no_rule": "未命中规则",
    "text_only": "纯文字跳过",
    "thin": "内容太单薄",
    "duplicate": "重复跳过",
    "ai_reject": "AI 拒绝",
    "ai_error": "AI 出错跳过",
    "roundup": "合集跳过",
    "no_target": "未捕获群",
    "send_failed": "发送失败",
    "skipped": "跳过",
    "halted": "暂停",
}


@dataclass
class LinkLine:
    original: str
    conv: Conversion


@dataclass
class PostContext:
    item: Item
    settings: Settings
    # MatchRules
    rule: Rule | None = None
    keyword: str | None = None
    # AIReview
    review_reason: str = ""
    # ConvertLinks
    link_count: int = 0
    main_links: list[LinkLine] = field(default_factory=list)
    filler_links: list[LinkLine] = field(default_factory=list)
    prose_raw: str = ""          # 用来生成正文的原文部分（凑单标记之前）
    # Roundup
    is_roundup: bool = False
    # Layout
    prose: str = ""
    # Render
    text: str = ""
    images: list[str] = field(default_factory=list)


class Step:
    """流水线步骤。run() 原地修改 ctx；返回 None 继续下一步，返回 Skip / Halt 结束。"""

    name = "step"

    async def run(self, ctx: PostContext, svc) -> "Skip | Halt | None":
        raise NotImplementedError
