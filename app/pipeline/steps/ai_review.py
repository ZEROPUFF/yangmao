"""AI 审核：规则粗筛之后，让 AI 判断这条值不值得发。

是否审核：全局 ai_review.enabled 打开，并且命中的规则 ai_review.enabled 也打开。
审核标准（提示词）和用哪套 AI 接口，规则里能单独指定，留空用全局设置。
AI 出错时按 ai_review.on_error 处理：pass=放行，skip=不发。
"""

import json
import re

from ...integrations.ai import AIConfigError, AIError, chat, get_profile
from ...log import log
from ..context import Skip, Step
from ..text import URL_RE

FORMAT_INSTRUCTION = (
    "\n\n只输出一个 JSON 对象，不要输出任何其他文字："
    '{"pass": true 或 false, "reason": "不超过20字的理由"}'
)
LINK_NOTE = "\n\n注意：正文里的网址已替换成「[链接]」占位符，出现「[链接]」就表示那里有真实的链接，不要因此判定没有链接。"
JSON_RE = re.compile(r"\{.*\}", re.S)


def parse_verdict(out):
    """从 AI 回复里解析 (是否通过, 理由)；解析不了抛 AIError。"""
    m = JSON_RE.search(out or "")
    if not m:
        raise AIError(f"回复里没有 JSON: {out[:100]!r}")
    try:
        data = json.loads(m.group(0))
    except ValueError as e:
        raise AIError(f"JSON 解析失败: {out[:100]!r}") from e
    passed = data.get("pass")
    if isinstance(passed, str):
        passed = passed.strip().lower() in ("true", "yes", "1", "通过", "是")
    if not isinstance(passed, bool):
        raise AIError(f"pass 字段不是布尔值: {out[:100]!r}")
    return passed, str(data.get("reason") or "").strip()


async def review(http, settings, rule, item):
    """返回 (是否通过, 理由)。AI 调用或解析失败抛 AIError。"""
    cfg = settings.ai.review
    profile = get_profile(settings, rule.ai_review.profile or cfg.profile)
    prompt = (rule.ai_review.prompt or cfg.prompt).strip() + LINK_NOTE + FORMAT_INSTRUCTION
    body = re.sub(r"\s+", " ", URL_RE.sub("[链接]", item.text or "")).strip()[: cfg.max_chars]
    user = f"分类：{item.category or '未知'}\n标题：{item.title}\n正文：{body or '（无）'}"
    out = await chat(http, profile, [
        {"role": "system", "content": prompt},
        {"role": "user", "content": user},
    ], temperature=0)
    return parse_verdict(out)


class AIReview(Step):
    name = "ai_review"

    async def run(self, ctx, svc):
        s, rule, item = ctx.settings, ctx.rule, ctx.item
        if not (s.ai.review.enabled and rule.ai_review.enabled):
            return None
        verdict, error = None, ""
        for _ in range(1 + max(0, s.ai.review.retries)):
            try:
                verdict = await review(svc.http, s, rule, item)
                break
            except AIConfigError as e:
                error = str(e)
                break  # 配置问题，重试也没用
            except Exception as e:  # noqa: BLE001 —— 超时、断网等；任何异常都不能让一条线报卡住整轮
                error = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
        if verdict is None:
            if s.ai.review.on_error == "skip":
                return Skip(f"{item.ref} AI 审核出错，按设置不发: {error}", code="ai_error")
            ctx.review_reason = f"AI 审核出错已放行：{error[:60]}"
            log(f"{item.ref} AI 审核出错，按设置放行: {error}")
            return None
        passed, reason = verdict
        ctx.review_reason = reason
        if not passed:
            return Skip(f"{item.ref}「{item.title[:30]}」AI 审核未通过：{reason}", code="ai_reject")
        log(f"{item.ref}「{item.title[:30]}」AI 审核通过：{reason}")
        return None
