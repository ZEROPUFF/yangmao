import re

from ...integrations.ai import chat_completion
from ...log import log
from ..context import Step
from ..text import TKL_TEXT_RE, URL_RE, clean_prose, strip_order_tail

AI_SYSTEM_PROMPT = (
    "你是QQ群线报排版助手。把给定的线报正文整理成干净易读的群消息正文："
    "保留所有价格、优惠力度、规格、领取步骤等关键信息，数字和金额一字不改；"
    "删掉重复出现的标题、口水话、乱码和无意义符号；"
    "不要添加原文没有的信息，不要输出链接、不要输出口令、不要用Markdown；"
    "控制在150字以内，可自然分行。"
)


class Layout(Step):
    """生成正文：开了 AI 排版就先试 AI，失败或结果不合规退回规则清洗。"""

    name = "layout"

    async def run(self, ctx, svc):
        s = ctx.settings
        prose = None
        if s.enable_ai_layout:
            prose = await ai_rewrite_prose(svc.http, s, ctx.item.title, ctx.prose_raw)
        if not prose:
            prose = clean_prose(ctx.prose_raw, ctx.item.title)
        ctx.prose = strip_order_tail(prose)
        return None


async def ai_rewrite_prose(http, s, title, raw_text):
    """只排版不碰链接口令；任何异常都返回 None。"""
    key = (s.ai_api_key or "").strip()
    base = (s.ai_base_url or "").strip().rstrip("/")
    model = (s.ai_model or "").strip()
    if not key or not base or not model:
        return None
    text = re.sub(r"\s+", " ", URL_RE.sub("", raw_text or "")).strip()
    if len(text) < 10:
        return None
    try:
        out = await chat_completion(http, base, key, model, [
            {"role": "system", "content": AI_SYSTEM_PROMPT},
            {"role": "user", "content": f"标题：{title}\n正文：{text[:1200]}"},
        ])
    except Exception as e:
        log(f"AI 排版失败（用老排版）: {e}")
        return None
    # 安全闸：空的、过长的、夹带链接或口令的一律不用——口令只能由转链生成
    if not out or len(out) > 400 or "http" in out or TKL_TEXT_RE.search(out):
        log("AI 排版结果不合规（用老排版）")
        return None
    log("AI 排版已应用")
    return out
