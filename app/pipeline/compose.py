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
    """纯文字版（经典发送、处理记录）：步骤写成「① 领券」顶格，商品名写成「◆ 商品」，它们前面空一行。"""
    lines = []
    for kind, value in number_steps(rows):
        if kind in ("step", "step_code", "item") and lines and lines[-1] != "":
            lines.append("")
        if kind in ("step", "step_code"):
            lines.append(f"{value[0]} {value[1]}")
        elif kind == "item":
            lines.append(f"◆ {value}")
        else:
            lines.append(value)
    return "\n".join(lines)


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
    # 要发的链接（店铺首页之类已经在 tokenize 时去掉了）一个都不能少：少了多半是 AI 把后面的商品漏了
    missing = [t for t, (k, _) in tokens.items() if k == "url" and t not in used]
    if missing:
        return None, f"漏了链接 {missing[:3]}"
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
    # 步骤不能编：原文没提到券，AI 却写了「领券」；原文没说凑单 / 加购，却写了这一步
    src = source_text.replace("劵", "券")
    for line in body.split("\n"):
        if not STEP_MARK_RE.match(line):
            continue
        step = line.replace("劵", "券")
        for word, need in (("券", "券|领"), ("凑单", "凑"), ("加购", "加购|加车|购物车"), ("口令", "口令|〔口令")):
            if word in step and not re.search(need, src):
                return None, f"编了原文没有的步骤「{STEP_MARK_RE.sub('', line).strip()[:12]}」"
    why = _check_link_places(body, source_text)
    if why:
        return None, why
    return body, ""


# 步骤行里的动作 → 原文里这个链接前面应该能找到的字
_ACTION_NEED = (("凑", "凑"), ("领", "领|券|劵"), ("券", "领|券|劵"), ("加购", "加购|加车|购物车"), ("拍", "拍|下单|购买"),
                ("淘金币", "淘金币"))
_NAME_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]{4,}")


def _check_link_places(body, source_text):
    """链接要放对位置：AI 写在某个链接前面的步骤 / 商品名，原文里这个链接前面（到上一个链接为止）也得有。
    能拦住「凑单」挂错链接、商品名和链接对不上、几个链接堆在最后这类问题。"""
    # 原文里每个链接前面那一段文字（上一个链接之后到这个链接之前）
    before, last = {}, 0
    for m in TOKEN_RE.finditer(source_text):
        if m.group(0).startswith("〔链接"):
            before[m.group(0)] = source_text[last:m.start()].replace(" ", "").replace("劵", "券")
            last = m.end()
    lines = [ln.strip() for ln in body.split("\n") if ln.strip()]
    for i, line in enumerate(lines):
        if ITEM_MARK_RE.match(line):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if not nxt.startswith("〔链接"):
                return f"商品「{ITEM_MARK_RE.sub('', line)[:10]}」下面没紧跟链接"
        tok = TOKEN_RE.fullmatch(line)
        if not tok or not line.startswith("〔链接") or i == 0:
            continue
        prev = lines[i - 1]
        seg = before.get(line, "")
        if ITEM_MARK_RE.match(prev):
            name = _NAME_RE.search(ITEM_MARK_RE.sub("", prev).replace(" ", ""))
            if name and name.group(0)[:4] not in seg:
                return f"商品「{name.group(0)[:10]}」和它下面的链接对不上"
        elif STEP_MARK_RE.match(prev):
            step = STEP_MARK_RE.sub("", prev).replace("劵", "券")
            if re.fullmatch(r"\s*(?:下单|购买|去购买)\s*", step):
                continue   # 「▶ 下单」是提示词允许补的
            # 只看原文里紧挨在链接前面的几个字：「领取消费券后实付77元。下单：〔链接1〕」这个链接是下单的，不是领券的
            near = seg.strip()[-15:]
            for word, need in _ACTION_NEED:
                if word in step and not re.search(need, near):
                    return f"步骤「{step[:10]}」挂错了链接"
    return ""


# AI 排版结果里行首的标记：▶ 操作步骤，■ 商品名（多个商品时分段）。AI 自己写的编号去掉，由程序统一编
STEP_MARK_RE = re.compile(r"^\s*[▶►▷]\s*(?:[①-⑳]|\d{1,2}[.、．)）])?\s*")
ITEM_MARK_RE = re.compile(r"^\s*[■◆]\s*")


def render_ai_body(s, body, tokens, links):
    """AI 排好的正文 → 消息行。文字部分做发出前替换；原帖口令所在的那行整行原样（不替换，免得口令失效）。
    ▶ 开头的行是步骤（"step"，口令在里面时是 "step_code"），■ 开头的行是商品名（"item"）。"""
    rows = []
    for raw_line in body.split("\n"):
        kind_text = "text"
        if STEP_MARK_RE.match(raw_line):
            kind_text, raw_line = "step", STEP_MARK_RE.sub("", raw_line, count=1)
        elif ITEM_MARK_RE.match(raw_line):
            kind_text, raw_line = "item", ITEM_MARK_RE.sub("", raw_line, count=1)
        buf, has_tkl, first = "", False, True

        def flush():
            nonlocal buf, has_tkl, first
            text = buf.strip()
            if text:
                kind = kind_text if first else "text"   # 一行被链接切开时，只有开头那段算步骤 / 商品名
                if has_tkl:
                    rows.append(("step_code" if kind == "step" else "code", text))
                else:
                    rows.append((kind, obfuscate(s, text)))
                first = False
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
                flush()
                first = False
                rows.extend(link_lines(links[value]))
            else:
                buf += piece
        flush()
    return rows


# 一句话里出现这些动作，算一个操作步骤（领券、下单、加购……）
STEP_WORD_RE = re.compile(r"领.{0,10}?[券劵]|领取|抢[券劵]|下单|下箪|加购|加车|凑单|拍\d*件|拍下|拍：|^拍|付款|付定|复制.{0,6}口令|入口")
# 原帖自己编了号的行（1️⃣ ② 3. 4、）也算步骤，编号去掉由程序重编
NUMBERED_RE = re.compile(r"^\s*(?:\d\ufe0f?\u20e3|[①-⑳]|\d{1,2}[.、．)）])\s*")


def mark_inline_steps(rows):
    """程序排版（AI 没开或不合格）时整理结构：
    - 原帖自己编了号的行、以及紧挨在链接前面写着「领券 / 下单 / 加购 / 拍」这类动作的短句 → 步骤（编号加粗）；
    - 链接前面的其他文字（通常是「商品名 + 价格」）：一帖有好几个链接时合成一行商品名（◆ 加粗），
      只有一个链接时照常显示，链接前补一步「下单」；
    - 链接后面、下一个链接之前的说明照常显示。"""
    rows = list(rows)
    n_links = sum(1 for k, _ in rows if k == "url")
    out, block = [], []          # block：上一个链接之后攒下的文字行

    def flush_block(before_link):
        nonlocal block
        if not block:
            if before_link and n_links == 1:
                out.append(("step", "下单"))
            return
        if before_link:
            *intro, last = block
            if STEP_WORD_RE.search(last[1]) and len(last[1]) <= 30:
                out.extend(intro)
                out.append(("step", last[1].rstrip("：: ")))
            elif n_links > 1:
                out.append(("item", " ".join(v for _, v in block)))
            else:
                out.extend(block)
                out.append(("step", "下单"))
        else:
            out.extend(block)
        block = []

    for kind, value in rows:
        if kind == "text" and NUMBERED_RE.match(value) and len(value) <= 60:
            flush_block(False)
            out.append(("step", NUMBERED_RE.sub("", value, count=1).rstrip("：: ")))
        elif kind == "text":
            block.append((kind, value))
        elif kind == "url":
            flush_block(True)
            out.append((kind, value))
        else:   # 口令行：前面是步骤就跟着步骤，不然自成一步
            if block and STEP_WORD_RE.search(block[-1][1]) and len(block[-1][1]) <= 30:
                flush_block(True)
                if out and out[-1][0] == "step" and out[-1][1] == "下单":
                    out.pop()
            else:
                flush_block(False)
            out.append((kind, value))
    flush_block(False)
    return out


def number_steps(rows):
    """步骤按顺序编上 ①②③（每个商品段重新从 ① 开始）。返回新的行列表，步骤行的内容是 (编号, 文字)。"""
    out, n = [], 0
    for kind, value in rows:
        if kind == "item":
            n = 0
        if kind in ("step", "step_code"):
            n += 1
            out.append((kind, (_circled(n), value)))
        else:
            out.append((kind, value))
    return out


def _circled(n):
    return chr(0x2460 + n - 1) if 1 <= n <= 20 else f"{n}."


# ---------------- 程序排版 ----------------

def render_inline(s, raw, title, links):
    """按原文顺序排：文字原样（清理空白、截断过长的段），链接在原位置换成转链结果单独成行。
    店铺首页链接连同「店铺：」去掉；超出条数上限、重复出现的链接去掉。"""
    rows, buf, used, has_tkl = [], "", set(), False

    def flush():
        """把攒下的文字按原文的换行拆成多行（原帖网页里的正文有换行，列表接口的没有）。"""
        nonlocal buf, has_tkl
        for i, line in enumerate(buf.split("\n")):
            text = drop_title_echo(line, title) if not rows and i == 0 else line
            text = cut(tidy(text), SEGMENT_LIMIT)
            if text:
                rows.append(("code" if has_tkl and TKL_TEXT_RE.search(text) else "text", text))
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
    """标题加粗 + 正文 + 图片（同一行并排）。images: [(url, 宽, 高)]，宽高是显示尺寸。
    步骤「**① 领券**」、商品名「**◆ 商品**」加粗顶格，前面空一行；口令所在的行原样不转义，保证能复制。"""
    lines = [f"**{md_escape(title_line)}**"]
    for kind, value in number_steps(rows):
        if kind in ("step", "step_code", "item") and lines[-1] != "":
            lines.append("")
        if kind == "step":
            lines.append(f"**{value[0]} {md_escape(value[1])}**")
        elif kind == "step_code":
            lines.append(f"**{value[0]}** {value[1]}")
        elif kind == "item":
            lines.append(f"**◆ {md_escape(value)}**")
        elif kind == "url":
            lines.append(md_link(value))
        elif kind == "code":
            lines.append(value)
        else:
            lines.append(md_escape(value))
    if images:
        lines.append(" ".join(f"![图 #{w}px #{h}px]({u.replace(')', '%29').replace(' ', '%20')})" for u, w, h in images))
    return "\n".join(lines)
