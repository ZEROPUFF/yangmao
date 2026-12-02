"""纯文本处理工具：不联网、不读配置，方便单独测试。"""

import re

URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")
TKL_TEXT_RE = re.compile(r"(?:￥|¥|\$)[A-Za-z0-9]{6,}(?:￥|¥|\$)|！[A-Za-z0-9]{8,}！")
ACTION_MARKERS = ("#小程序", "小程序：", "小程序/", "wxaurl")
URL_TAIL_JUNK = ".,;:!?)*"  # 「-」不去：有的短链本身以 - 结尾

# 原帖里常省掉 https:// 的电商短链 / 商品页域名（例如「🔗 m.tb.cn/h.jpjbPwE」）。
# 只认这些域名，不是什么「xxx.com」都补，免得把正文里随口提到的网站名当成链接
BARE_LINK_HOSTS = (
    r"(?:m|s|e)\.tb\.cn", r"u\.jd\.com", r"3\.cn", r"item(?:\.m)?\.jd\.com", r"item\.taobao\.com",
    r"detail\.tmall\.com", r"s\.click\.taobao\.com", r"uland\.taobao\.com", r"mobile\.yangkeduo\.com",
    r"p\.pinduoduo\.com", r"v\.douyin\.com", r"t\.cn", r"dwz\.cn", r"url\.cn",
)
# 前面不能紧挨着字母数字和 / . : @（那是别的网址的一部分，或者已经带了 https://），后面要跟着 /路径
_BARE_LINK_RE = re.compile(r"(?<![A-Za-z0-9/.:@\-])((?:" + "|".join(BARE_LINK_HOSTS) + r")/[A-Za-z0-9])", re.I)

# 链接前面紧挨着「店铺：」的是店铺首页，不是这次的优惠，不发
SHOP_LABEL_RE = re.compile(r"(?:店铺链接|店铺首页|店铺|进店)\s*[:：]\s*$")


def add_scheme(raw):
    """给省掉了 https:// 的电商短链补上，后面识别链接、转链才认得。"""
    return _BARE_LINK_RE.sub(r"https://\1", raw or "")


# 微信小程序链接：mp://xxxx、#小程序://美团外卖/xxxx。QQ 里点不开，发到 QQ 前删掉
WECHAT_LINK_RE = re.compile(r"(?:#小程序://[^\s]+|mp://[A-Za-z0-9_\-./?=&%]+)")
# 删掉链接后一行只剩这些（序号、箭头、标点、空白、「领券：」「下单：」这类空动作）就整行去掉
_LEFTOVER_RE = re.compile(
    r"^[\s❶-❿①-⑳➀-➉⓵-⓾\d.、:：,，;；)）(（\-—~>»→【】\[\]\u2190-\u21ff\u2600-\u27bf\ufe0f\u20e3\U0001F300-\U0001FAFF]*"
    r"(?:(?:领券|领劵|领取|下单|下箪|链接|入口|购买|去购买|直达|传送门|地址)[\s:：]*)?$")


def strip_wechat_links(raw):
    """删掉正文里的微信小程序链接。返回 (新正文, 删掉了几个)。"""
    if not raw or ("mp://" not in raw and "小程序://" not in raw):
        return raw or "", 0
    return remove_entries(raw, WECHAT_LINK_RE, lambda m: True)


# 省掉了 https:// 的任意网址（m.weibo.cn/123/abc、1.mlj94.com/xyz）：只用来找出别人的链接删掉，不会拿去转链
BARE_ANY_RE = re.compile(
    r"(?<![A-Za-z0-9/.@:\-])(?:[A-Za-z0-9\-]+\.)+(?:cn|com|net|cc|top|vip|xyz|me|io|co|club|shop|site|ink|link|fun)"
    r"/[A-Za-z0-9/_\-.?=&%#~]+", re.I)
# 正文里所有「入口」：链接、口令、省掉了 https:// 的网址
ENTRY_RE = re.compile(f"(?P<url>{URL_RE.pattern})|(?P<tkl>{TKL_TEXT_RE.pattern})|(?P<bare>{BARE_ANY_RE.pattern})", re.I)


def remove_entries(raw, pattern, should_remove):
    """删掉 pattern 匹配到、且 should_remove(match) 为真的片段。返回 (新正文, 删掉了几个)。
    - 删完一行只剩序号、箭头、标点（「❶」「🔗」）的，整行去掉；和文字在同一行的只删片段本身；
    - 整行去掉的那几行上面紧挨着的说明行（「美团外卖🍱随机领28-13」），自己没有入口的，也一起去掉。"""
    if not raw:
        return raw or "", 0
    removed, rows = 0, []   # rows: [行文字, 这一行是不是整行删掉的]
    for line in raw.split("\n"):
        n = 0

        def sub(m):
            nonlocal n
            if should_remove(m):
                n += 1
                return ""
            return m.group(0)
        new = pattern.sub(sub, line)
        removed += n
        # 删完只剩零碎（序号、标点、「领取」「B」这种几个字）的整行去掉
        leftover = n and (_LEFTOVER_RE.match(new) or (not has_actionable(new) and meaningful_chars(new) <= 6))
        rows.append((line, True) if leftover else (new.rstrip() if n else line, False))
    # 「美团外卖🍱随机领28-13」下面紧跟的全是删掉的小程序链接：这行说明也没用了，一起去掉
    lines = []
    for i, (line, dropped) in enumerate(rows):
        if dropped:
            continue
        nxt = rows[i + 1][1] if i + 1 < len(rows) else False
        if nxt and line.strip() and not has_actionable(line):
            continue
        lines.append(line)
    return "\n".join(lines), removed


def has_actionable(raw):
    """正文里有没有群成员能直接用的东西：链接、淘口令/京口令、微信小程序标记。"""
    if not raw:
        return False
    if URL_RE.search(raw) or TKL_TEXT_RE.search(raw):
        return True
    return any(m in raw for m in ACTION_MARKERS)


def meaningful_chars(raw):
    """去掉链接和标点符号后剩下的有效字符数。"""
    return len(re.sub(r"[^\w\u4e00-\u9fff]+", "", URL_RE.sub("", raw or "")))


# 电商短链的短码是固定位数：京东 u.jd.com/ 后 7 位、淘宝 m.tb.cn/h. 后 7 位、拼多多 p.pinduoduo.com/ 后 8 位。
# 线报酷列表接口的正文没有换行，链接后面常粘着下一行的字母数字（u.jd.com/mazjpJo + pidan → mazjpJopidan、
# u.jd.com/mDqNRNF + 9.9 → mDqNRNF9.9），按位数截断就能分开。
_FIXED_CODE_RE = re.compile(
    r"^(https?://(?:u\.jd\.com/[A-Za-z0-9]{7}|(?:m|s)\.tb\.cn/h\.[A-Za-z0-9]{7}|p\.pinduoduo\.com/[A-Za-z0-9]{8}))"
    r"(?=[A-Za-z0-9.\-])(?!\?)",
)


def _cut_fixed_code(url):
    """按短码位数切开粘了字的电商短链，返回 (链接, 粘上的尾巴)。不是这几种短链、或者没粘字时尾巴为空。"""
    m = _FIXED_CODE_RE.match(url)
    if not m:
        return url, ""
    return m.group(1), url[m.end(1):]


def _split_urls(match_text):
    """一个匹配里可能粘着好几个链接（…abchttps://…），拆开；去掉每个链接尾巴上的标点；
    电商短链按短码位数截断，粘上的字放回正文。返回 [(片段, 是否链接)]，片段按原顺序拼起来等于原文。"""
    out = []
    pieces = re.split(r"(?=https?://)", match_text)
    for piece in pieces:
        if not piece:
            continue
        url, glued = _cut_fixed_code(piece)
        if glued:
            out.append((url, True))
            out.append((glued, False))
            continue
        core = piece.rstrip(URL_TAIL_JUNK)
        if core.startswith("http") and len(core) > len("https://"):
            out.append((core, True))
            if core != piece:
                out.append((piece[len(core):], False))
        else:
            out.append((piece, False))
    return out


def segment(raw):
    """把正文按顺序切成片段：("text", 文字) / ("url", 链接) / ("tkl", 原文里的口令)。"""
    raw = raw or ""
    pattern = re.compile(f"(?P<url>{URL_RE.pattern})|(?P<tkl>{TKL_TEXT_RE.pattern})")
    parts, last = [], 0
    for m in pattern.finditer(raw):
        if m.start() > last:
            parts.append(("text", raw[last:m.start()]))
        if m.group("url"):
            for piece, is_url in _split_urls(m.group("url")):
                parts.append(("url" if is_url else "text", piece))
        else:
            parts.append(("tkl", m.group(0)))
        last = m.end()
    if last < len(raw):
        parts.append(("text", raw[last:]))
    return parts


def extract_links(raw):
    """按出现顺序提取去重后的链接，返回 [(链接, 是否店铺链接)]。"""
    parts = segment(raw)
    found, seen = [], set()
    for i, (kind, value) in enumerate(parts):
        if kind != "url" or value in seen:
            continue
        seen.add(value)
        prev = parts[i - 1][1] if i and parts[i - 1][0] == "text" else ""
        found.append((value, bool(SHOP_LABEL_RE.search(prev[-12:]))))
    return found


def tidy(text):
    """折叠空白、去掉链接删掉后留在行首行尾的零碎标点。"""
    text = " ".join((text or "").split())
    text = re.sub(r"\s+([,，;；。:：)）])", r"\1", text)
    return text.strip(" ,，;；、·…—-~")


def cut(text, limit):
    """超过 limit 字时在句读处截断，不硬切半句。"""
    if len(text) <= limit:
        return text
    head = text[:limit]
    for sep in ("。", "！", "，", "、", " "):
        idx = head.rfind(sep)
        if idx > limit * 0.6:
            return head[:idx].rstrip(" ，,。")
    return head.rstrip(" ，,。")


def drop_title_echo(text, title):
    """正文开头把标题又写了一遍的，去掉。"""
    if title and title in text[: len(title) + 10]:
        text = text.replace(title, "", 1)
    return text


def strip_order_tail(prose):
    """去掉正文结尾孤零零的「下单：」。"""
    return re.sub(r"(?:下单|去购买)\s*[:：]?\s*$", "", prose).rstrip("：:，, ")
