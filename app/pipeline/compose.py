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


def link_lines(ll):
    """一个链接的转链结果变成消息行：推广链接（淘宝口令模式不放链接）+ 口令行。"""
    lines = []
    if not ll.conv.drop_link:
        lines.append(ll.conv.url or ll.original)
    if ll.conv.extra:
        lines.append(ll.conv.extra)
    return lines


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
    """AI 排好的正文 → 消息行。文字部分做发出前替换，链接和口令行原样。"""
    lines = []
    for raw_line in body.split("\n"):
        buf = ""
        for piece in re.split(f"({TOKEN_RE.pattern})", raw_line):
            if not piece:
                continue
            if TOKEN_RE.fullmatch(piece):
                kind, value = tokens[piece]
                if kind == "tkl":
                    buf += value
                    continue
                if buf.strip():
                    lines.append(obfuscate(s, buf.strip()))
                buf = ""
                lines.extend(link_lines(links[value]))
            else:
                buf += piece
        if buf.strip():
            lines.append(obfuscate(s, buf.strip()))
    return lines


# ---------------- 程序排版 ----------------

def render_inline(s, raw, title, links):
    """按原文顺序排：文字原样（清理空白、截断过长的段），链接在原位置换成转链结果单独成行。
    店铺首页链接连同「店铺：」去掉；超出条数上限、重复出现的链接去掉。"""
    rows, buf, used = [], "", set()   # rows: [(是否文字, 内容)]

    def flush():
        nonlocal buf
        text = drop_title_echo(buf, title) if not rows else buf
        text = cut(tidy(text), SEGMENT_LIMIT)
        if text:
            rows.append((True, text))
        buf = ""

    for kind, value in segment(raw):
        if kind == "url":
            if value in links and value not in used:
                used.add(value)
                flush()
                rows.extend((False, line) for line in link_lines(links[value]))
            else:
                buf = SHOP_LABEL_RE.sub("", buf)
        else:
            buf += value
    flush()
    # 最后一段文字结尾的「下单：」后面已经没有链接了，去掉
    if rows and rows[-1][0]:
        tail = strip_order_tail(rows[-1][1])
        rows[-1:] = [(True, tail)] if tail else []
    return [obfuscate(s, text) if is_text else text for is_text, text in rows]
