"""线报的描述检查（不靠 AI）：转发程序和小工具共用。

1. 步骤（领、拍、下单……）单独成行时，到下一个步骤之前必须有链接或口令，否则不通过；
2. 整段既没有价格，标题也说不出商品名（能认的字少于 4 个），不通过。
"""

import re

from .text import segment

# 步骤行：整行就是这些词（可带冒号），例如「领」「拍」「下单」
STEP_LINE_RE = re.compile(r"^\s*(领券?|去领|拍|下单|加购|凑单|去购买)\s*[：:]?\s*$")
PRICE_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:元|💰|¥|亓)")
NAME_CHARS_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")


def check_post(title, raw):
    """通过返回 None，不通过返回原因（一句话）。raw 是正文，换行要保留（列表接口的正文没有换行，不能用来查步骤）。"""
    pending = None   # 还没等到链接的步骤名
    for kind, value in segment(raw or ""):
        if kind == "text":
            for line in value.split("\n"):
                m = STEP_LINE_RE.match(line)
                if not m:
                    continue
                if pending:
                    return f"「{pending}」后面没有链接，「{m.group(1)}」又开始了"
                pending = m.group(1)
        else:   # 链接或口令：前面的步骤有了链接
            pending = None
    if pending:
        return f"「{pending}」后面没有链接"
    if not PRICE_RE.search(raw or "") and len(NAME_CHARS_RE.findall(title or "")) < 4:
        return "没有价格，标题也说不出是什么商品"
    return None
