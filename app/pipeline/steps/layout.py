import re

from ...integrations.ai import chat, get_profile
from ...log import log
from ..context import Step
from ..text import TKL_TEXT_RE, URL_RE, clean_prose, strip_order_tail


class Layout(Step):
    """生成正文：开了 AI 排版就先试 AI，失败或结果不合规退回规则清洗。
    用哪套 AI 接口、提示词是什么，见 config.json 的 ai_layout。"""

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
    text = re.sub(r"\s+", " ", URL_RE.sub("", raw_text or "")).strip()
    if len(text) < 10:
        return None
    try:
        profile = get_profile(s, s.ai_layout.profile)
        out = await chat(http, profile, [
            {"role": "system", "content": s.ai_layout.prompt},
            {"role": "user", "content": f"标题：{title}\n正文：{text[:1200]}"},
        ])
    except Exception as e:  # noqa: BLE001
        log(f"AI 排版失败（用老排版）: {e}")
        return None
    # 安全闸：空的、过长的、夹带链接或口令的一律不用——口令只能由转链生成
    if not out or len(out) > 400 or "http" in out or TKL_TEXT_RE.search(out):
        log("AI 排版结果不合规（用老排版）")
        return None
    log("AI 排版已应用")
    return out
