"""消息正文的组装：AI 排版用的占位符、AI 结果校验、程序排版（AI 没开或失败时用）。

链接和口令始终由程序放进去：
  - 给 AI 的原文里，链接换成〔链接1〕、原帖自带的口令换成〔口令1〕；
  - AI 只负责整理文字、决定占位符放在哪里、去掉无关的占位符；
  - 程序再把占位符换回转好的推广链接 / 口令。AI 编不出新链接，也改不了口令。
"""

import re

from .replace import obfuscate
from .text import SHOP_LABEL_RE, TKL_TEXT_RE, cut, drop_title_echo, segment, strip_order_tail, tidy

TOKEN_RE = re.compile(r"〔(?:链接|口令)\d+〕")
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
SEGMENT_LIMIT = 160   # 程序排版时每段文字最多多少字
AI_TEXT_LIMIT = 400   # AI 排版结果去掉占位符后最多多少字


# 正文由「行」组成，每行是 (类型, 内容)：
#   ("text", 文字)  已做过发出前替换；Markdown 里要转义
#   ("url", 链接)   Markdown 里做成可点的链接
#   ("code", 口令行) 原样，不转义不替换，保证能复制


def link_lines(ll):
    """一个链接的转链结果变成消息行：推广链接（淘宝口令模式不放链接）+ 口令行。"""
    rows = []
    if not ll.conv.drop_link:
        rows.append(("url", ll.conv.url or ll.original))
    if ll.conv.extra:
        rows.append(("code", ll.conv.extra))
    return rows


def rows_to_text(rows):
    return "\n".join(v for _, v in rows)


# ---------------- AI 排版 ----------------

def tokenize(raw, links):
    """原文 → (带占位符的原文, {占位符: ("url"|"tkl", 原文)})。
    不发的链接（店铺首页、超出条数上限、重复出现的）直接去掉；去掉店铺链接时连「店铺：」一起去掉。"""
    out, tokens, used = [], {}, set()
    n_link = n_tkl = 0
    for kind, value in segment(raw):
        if kind == "text":
            out.append(value)
        elif kind == "url":
            if value in links and value not in used:
                used.add(value)
                n_link += 1
                tok = f"〔链接{n_link}〕"
                tokens[tok] = ("url", value)
                out.append(tok)
            elif out and SHOP_LABEL_RE.search(out[-1][-12:]):
                out[-1] = SHOP_LABEL_RE.sub("", out[-1])
        else:
            n_tkl += 1
            tok = f"〔口令{n_tkl}〕"
            tokens[tok] = ("tkl", value)
            out.append(tok)
    return "".join(out), tokens


def check_ai_body(body, tokens, source_text):
    """校验 AI 排版结果。合格返回整理后的正文，不合格返回 (None, 原因)。"""
    body = (body or "").strip()
    if not body:
        return None, "结果为空"
    if re.search(r"https?://|www\.", body, re.I) or TKL_TEXT_RE.search(body):
        return None, "结果里自己写了链接或口令"
    used = TOKEN_RE.findall(body)
    fake = [t for t in used if t not in tokens]
    if fake:
        return None, f"编造了占位符 {fake[:3]}"
    if any(k == "url" for k, _ in tokens.values()) and not any(tokens[t][0] == "url" for t in used):
        return None, "把链接全删了"
    # 同一个占位符只留第一次出现
    seen = set()

    def dedupe(m):
        t = m.group(0)
        if t in seen:
            return ""
        seen.add(t)
        return t
    body = TOKEN_RE.sub(dedupe, body)
    plain = TOKEN_RE.sub("", body)
    if len(plain) > AI_TEXT_LIMIT:
        return None, f"太长（{len(plain)} 字）"
    allowed = set(NUM_RE.findall(source_text))
    extra = [n for n in NUM_RE.findall(plain) if n not in allowed]
    if extra:
        return None, f"出现了原文没有的数字 {extra[:3]}"
    return body, ""


def render_ai_body(s, body, tokens, links):
    """AI 排好的正文 → 消息行。文字部分做发出前替换；原帖口令所在的那行整行原样（不替换，免得口令失效）。"""
    rows = []
    for raw_line in body.split("\n"):
        buf, has_tkl = "", False
        for piece in re.split(f"({TOKEN_RE.pattern})", raw_line):
            if not piece:
                continue
            if TOKEN_RE.fullmatch(piece):
                kind, value = tokens[piece]
                if kind == "tkl":
                    buf += value
                    has_tkl = True
                    continue
                if buf.strip():
                    rows.append(("code", buf.strip()) if has_tkl else ("text", obfuscate(s, buf.strip())))
                buf, has_tkl = "", False
                rows.extend(link_lines(links[value]))
            else:
                buf += piece
        if buf.strip():
            rows.append(("code", buf.strip()) if has_tkl else ("text", obfuscate(s, buf.strip())))
    return rows


# ---------------- 程序排版 ----------------

def render_inline(s, raw, title, links):
    """按原文顺序排：文字原样（清理空白、截断过长的段），链接在原位置换成转链结果单独成行。
    店铺首页链接连同「店铺：」去掉；超出条数上限、重复出现的链接去掉。"""
    rows, buf, used, has_tkl = [], "", set(), False

    def flush():
        nonlocal buf, has_tkl
        text = drop_title_echo(buf, title) if not rows else buf
        text = cut(tidy(text), SEGMENT_LIMIT)
        if text:
            rows.append(("code" if has_tkl else "text", text))
        buf, has_tkl = "", False

    for kind, value in segment(raw):
        if kind == "url":
            if value in links and value not in used:
                used.add(value)
                flush()
                rows.extend(link_lines(links[value]))
            else:
                buf = SHOP_LABEL_RE.sub("", buf)
        else:
            buf += value
            has_tkl = has_tkl or kind == "tkl"
    flush()
    # 最后一段文字结尾的「下单：」后面已经没有链接了，去掉
    if rows and rows[-1][0] == "text":
        tail = strip_order_tail(rows[-1][1])
        rows[-1:] = [("text", tail)] if tail else []
    return [("text", obfuscate(s, v)) if k == "text" else (k, v) for k, v in rows]


# ---------------- Markdown ----------------

# 原帖文字里常见、但在 Markdown 里有特殊含义的符号（例如「500g*2包*24盒」会被当成斜体）
_MD_INLINE_RE = re.compile(r"([\\`*_~\[\]<>|])")
_MD_LINE_START_RE = re.compile(r"^(\s*)([#>+\-]|\d+\.)(?=\s)")


def md_escape(text):
    text = _MD_INLINE_RE.sub(r"\\\1", text)
    return _MD_LINE_START_RE.sub(lambda m: m.group(1) + "\\" + m.group(2), text)


def md_link(url):
    shown = re.sub(r"^https?://", "", url)
    if len(shown) > 40:
        shown = shown[:38] + "…"
    return f"[🔗 {md_escape(shown)}]({url.replace(')', '%29').replace(' ', '%20')})"


def to_markdown(title_line, rows, images):
    """标题加粗 + 正文 + 图片（同一行并排）。images: [(url, 宽, 高)]，宽高是显示尺寸。"""
    lines = [f"**{md_escape(title_line)}**"]
    for kind, value in rows:
        if kind == "url":
            lines.append(md_link(value))
        elif kind == "code":
            lines.append(value)
        else:
            lines.append(md_escape(value))
    if images:
        lines.append(" ".join(f"![图 #{w}px #{h}px]({u.replace(')', '%29').replace(' ', '%20')})" for u, w, h in images))
    return "\n".join(lines)
