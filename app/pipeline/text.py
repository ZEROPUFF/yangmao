"""纯文本处理工具：不联网、不读配置，方便单独测试。"""

import re

URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")
TKL_TEXT_RE = re.compile(r"(?:￥|¥|\$)[A-Za-z0-9]{6,}(?:￥|¥|\$)|！[A-Za-z0-9]{8,}！")
FILLER_MARK_RE = re.compile(r"(?:凑单推荐|推荐凑单|凑单商品|凑单)\s*[:：]")
ACTION_MARKERS = ("#小程序", "小程序：", "小程序/", "wxaurl")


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


def extract_links(raw):
    """按出现顺序提取去重后的链接，返回 [(url, 在原文中的位置)]。"""
    found, seen = [], set()
    for m in URL_RE.finditer(raw or ""):
        u = m.group(0).rstrip(".,;:!?)")
        if u not in seen:
            seen.add(u)
            found.append((u, m.start()))
    return found


def split_main_filler(raw, found):
    """把链接分成主品和凑单两组。
    原文有「凑单推荐：」标记就按标记分；没有标记时第一条是主品、其余算凑单。
    返回 (主品链接, 凑单链接, 标记位置或 None)。"""
    marker = FILLER_MARK_RE.search(raw or "")
    main, filler = [], []
    for i, (u, pos) in enumerate(found):
        if (marker and pos > marker.start()) or (not marker and i > 0):
            filler.append(u)
        else:
            main.append(u)
    return main, filler, (marker.start() if marker else None)


def clean_prose(raw, title):
    """正文清洗：去掉链接、去掉与标题重复的部分、折叠空白、整段截断不切链接。"""
    text = URL_RE.sub("", raw or "")
    text = " ".join(text.split())
    if title and title in text:
        text = text.replace(title, "", 1).strip(" ，。·:：")
    text = text.strip(" 、。，·…—-~")
    if len(text) > 140:
        cut = text[:140]
        for sep in ("。", "，", "、", " "):
            idx = cut.rfind(sep)
            if idx > 80:
                cut = cut[:idx]
                break
        text = cut.rstrip(" ，。")
    return text


def strip_order_tail(prose):
    """去掉正文结尾孤零零的「下单：」。"""
    return re.sub(r"下单\s*[:：]?\s*$", "", prose).rstrip("：:，, ")
