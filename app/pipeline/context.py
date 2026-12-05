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
    "queued": "进汇总",
    "no_rule": "未命中规则",
    "text_only": "纯文字跳过",
    "wechat_only": "只有微信小程序",
    "not_ours": "别人的推广",
    "search_code": "别人的搜索码",
    "qr_code": "带二维码",
    "thin": "内容太单薄",
    "aff": "别人的邀请链接",
    "duplicate": "重复跳过",
    "ai_reject": "AI 拒绝",
    "ai_error": "AI 出错跳过",
    "roundup": "合集跳过",
    "category_off": "大类不在白名单",
    "unclear": "步骤缺链接 / 描述不清",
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
    # Normalize：从正文里删掉的微信小程序链接（mp://、#小程序://）个数，QQ 里点不开
    wechat_removed: int = 0
    # Attribution / OwnLinksOnly：去掉的别人的链接、口令个数（去掉之后没入口了就不发）
    others_removed: int = 0
    # MatchRules
    rule: Rule | None = None
    keyword: str | None = None
    # AIReview
    review_reason: str = ""
    # Classify：{"main": 大类, "sub": 品类, "price": 价格, "per_unit": 是不是单价, "by": "关键词"|"AI"|""}
    goods: dict = field(default_factory=dict)
    # Enqueue：汇总模式下攒起来时给的编号；to_digest = 发报群这边进汇总（有直发群时照样往下做，发送那步再攒）
    digest_code: str = ""
    to_digest: bool = False
    # PriceJudge：价格判定结果。price_verdict 是 best / near / good 等；price_urgent = 走急单（best / near）
    price_verdict: str = ""
    price_label: str = ""
    price_urgent: bool = False
    published: bool = False   # SendToGroup：已成功发到发报群
    # 群友 @机器人 取链接时做的回复（不是发到群里的线报）；领券落地页默认只用在这里
    for_reply: bool = False
    # ConvertLinks
    link_count: int = 0                                         # 正文里的链接数（不含店铺链接）
    links: dict[str, LinkLine] = field(default_factory=dict)    # 要发的链接：原链接 → 转链结果，按原文顺序
    # Roundup
    is_roundup: bool = False
    # Layout：AI 排好的正文（链接和口令是〔链接1〕〔口令1〕这样的占位符）；None 表示用程序排版
    ai_body: str | None = None
    ai_tokens: dict[str, tuple[str, str]] = field(default_factory=dict)  # 占位符 → ("url"|"tkl", 原文)
    # Render
    text: str = ""          # 纯文字版本（经典发送、处理记录用）
    markdown: str = ""      # Markdown 版本（文字 + 可点链接 + 所有图片在一条消息里）
    wechat_text: str = ""   # 微信版（开了 wechat 才有）：纯文字，淘宝发淘口令
    images: list[str] = field(default_factory=list)


class Step:
    """流水线步骤。run() 原地修改 ctx；返回 None 继续下一步，返回 Skip / Halt 结束。"""

    name = "step"

    async def run(self, ctx: PostContext, svc) -> "Skip | Halt | None":
        raise NotImplementedError
