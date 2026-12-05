"""流水线执行器。改处理顺序、加减步骤只需要改 DEFAULT_STEPS。"""

from dataclasses import dataclass, field

from ..integrations.convert import platform_of
from ..log import log, trace
from .context import Halt, PostContext, Skip
from .steps import (
    AffFilter, AIReview, Attribution, Classify, ConvertLinks, Dedupe, Enqueue, Layout, MatchRules, Normalize, OwnLinksOnly,
    PostCheck, PostImages, PriceJudge, QualityGate, Render, RequireTarget, Roundup, SendToGroup,
)

DEFAULT_STEPS = [
    Normalize(),      # 变体写法还原成本字（亓→元 等）
    MatchRules(),     # 规则匹配，决定发不发、用什么标签
    RequireTarget(),  # 目标群还没捕获就先停
    AffFilter(),      # 带别人邀请码 / aff 链接的不发
    QualityGate(),    # 纯文字、太单薄的不发
    Dedupe(),         # 和最近发过的标题相似就不发
    PriceJudge(),     # 价格判定：best / near 走急单（不进汇总）；good 发送时加一行判定
    AIReview(),       # AI 审核（按规则开关；放在转链前，被拒的不浪费转链调用）
    Classify(),       # 商品分类和价格（统计面板用；关键词认不出才问 AI）
    PostImages(),     # 取原帖正文和图片（只对要发的线报请求原帖页面；列表里的正文没换行，链接会粘字）
    PostCheck(),      # 描述检查：步骤后面没链接、描述不清的不发（要看原帖的换行，所以放在取正文之后）
    Attribution(),    # 去掉别人的推广：转不了的网站链接、别人的搜索码；提到扫码的不用原帖图
    Enqueue(),        # 汇总模式：不急的先攒着，后面的等群友来要时再做
    ConvertLinks(),   # 转链 + 商品图
    OwnLinksOnly(),   # 转链失败的链接去掉，原帖淘口令换成自己的
    Roundup(),        # 合集判定
    Layout(),         # 正文排版（AI 或规则清洗）
    Render(),         # 组装消息
    SendToGroup(),    # 发送
]


@dataclass
class Outcome:
    kind: str          # "sent" / "skipped" / "halted"
    reason: str = ""
    code: str = ""     # 细分原因，见 context.OUTCOME_LABELS
    rule: str = ""     # 命中的规则名（没命中为空）
    detail: str = ""   # 补充说明，例如 AI 审核通过的理由
    text: str = ""     # 发出去（或本应发出去）的消息正文
    # 电商链接（京东 / 淘宝 / 拼多多）的转链结果：[{"platform": "jd", "ok": True}, ...]；其他网站的链接不在里面
    links: list = field(default_factory=list)
    # 处理记录（存进 data.db 的 posts 表）用
    link_details: list = field(default_factory=list)   # 所有要发的链接：原链接、平台、推广链接、成没成
    events: list = field(default_factory=list)         # 处理期间写的日志 [[时间戳, 内容], ...]
    raw: str = ""                                       # 原文（读到原帖正文的话是原帖正文）
    goods: dict = field(default_factory=dict)          # 商品分类和价格，见 PostContext.goods
    price_verdict: str = ""                             # 价格判定档次（best / near / good），没判定为空
    urgent_pushed: bool = False                         # 按价格判定作为急单推到了发报群（时段选品时排除）


class Pipeline:
    def __init__(self, steps=None):
        self.steps = list(steps or DEFAULT_STEPS)

    async def process(self, item, svc, settings=None):
        ctx = PostContext(item=item, settings=settings or svc.config.get())
        with trace() as events:
            outcome = await self._run(ctx, svc)
        outcome.events = events
        outcome.link_details = self._link_details(ctx)
        outcome.raw = ctx.item.text or ""
        outcome.goods = dict(ctx.goods)
        outcome.price_verdict = ctx.price_verdict
        outcome.urgent_pushed = bool(ctx.price_urgent and ctx.published and outcome.kind == "sent")
        return outcome

    async def _run(self, ctx, svc):
        for step in self.steps:
            result = await step.run(ctx, svc)
            if isinstance(result, (Skip, Halt)):
                kind = "skipped" if isinstance(result, Skip) else "halted"
                if not getattr(result, "quiet", False):
                    log(result.reason)
                return Outcome(kind, result.reason, result.code, self._rule(ctx), ctx.review_reason, ctx.text,
                               self._links(ctx))
        return Outcome("sent", "", "sent", self._rule(ctx), ctx.review_reason, ctx.text, self._links(ctx))

    @staticmethod
    def _rule(ctx):
        return ctx.rule.name if ctx.rule else ""

    @staticmethod
    def _links(ctx):
        out = []
        for url, line in ctx.links.items():
            platform = platform_of(url)
            if platform:
                out.append({"platform": platform, "ok": bool(line.conv.url)})
        return out

    @staticmethod
    def _link_details(ctx):
        out = []
        for url, line in ctx.links.items():
            platform = platform_of(url)
            out.append({
                "original": url,
                "platform": platform or "",
                # 只有京东 / 淘宝 / 拼多多算转链成没成；其他网站的链接原样发，ok 为 None
                "ok": bool(line.conv.url) if platform else None,
                "url": line.conv.url or "",
                "extra": line.conv.extra or "",
                "commission": line.conv.commission,
            })
        return out
