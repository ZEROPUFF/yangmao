"""只发自己的推广（filter.own）：判断正文里每个链接 / 口令能不能变成自己的，不能的去掉。

两步：
  1. 转链前（steps/attribution.py 的 Attribution）：去掉肯定不是自己的——转不了的网站、平台关了或账号没填的、
     省掉了 https:// 的别人网址；淘宝转链不可用时去掉原帖口令。别人的搜索码整条不发。
  2. 转链后（OwnLinksOnly）：京东 / 淘宝 / 拼多多链接转链失败的去掉；原帖淘口令换成自己的，换不了的去掉。
"""

import re
from urllib.parse import urlsplit

from ..integrations.convert import platform_of
from ..integrations.pdd import pdd_ready
from .text import ENTRY_RE, TKL_TEXT_RE, URL_RE, remove_entries

# 别人的搜索码 / 口令：「美团app搜 222550」「支付宝搜【红包88】」「吱口令」
SEARCH_CODE_RES = [
    re.compile(r"(?:美团|饿了么|淘宝|闪购|支付宝|京东|抖音|快手|拼多多|云闪付|微信|小红书|高德|滴滴)\s*"
               r"(?:app|APP|App|首页)?\s*(?:里|上|内)?\s*(?:搜索?|搜一搜)\s*[【\[「“\"『]?\s*[A-Za-z0-9\u4e00-\u9fff]{2,}?\d{3,}"),
    # 括号里带数字的搜索词基本都是推广码（「搜【222550】」「搜【红包88】」）；「搜 抽纸」这种普通搜索不算
    re.compile(r"(?:搜索?|搜一搜)\s*[【\[「“\"『]\s*[A-Za-z0-9\u4e00-\u9fff]*\d{2,}[A-Za-z0-9\u4e00-\u9fff]*\s*[】\]」”\"』]"),
    re.compile(r"吱口令|支付宝口令|饿了么口令|美团口令|团口令"),
]
SCAN_RE = re.compile(r"扫码|扫一扫|二维码|长按识别|识别图中|扫描")
# 银行类线报（立减金、云闪付、信用卡活动……）：这类最爱贴二维码
BANK_RE = re.compile(r"银行|建行|工行|农行|招行|交行|中行|浦发|邮储|中信|光大银|民生银|兴业|广发|华夏银|平安银|浙商|北京银|上海银|"
                     r"农商|信用社|立减金|立减J|立减jin|银hang|云闪付|信用卡|xyk|储蓄卡|借记卡|数字人民币|数币|手机银行|掌银",
                     re.I)


def is_bank(text):
    return bool(BANK_RE.search(text or ""))


def find_search_code(text):
    for p in SEARCH_CODE_RES:
        m = p.search(text or "")
        if m:
            return m.group(0)
    return None


def platform_ready(s, platform):
    """这个平台现在能不能转成自己的链接。"""
    c = s.convert
    if not (c.enabled and c.zhetaoke.appkey):
        return False
    if platform == "jd":
        return c.jd.enabled and bool(c.jd.union_id)
    if platform == "taobao":
        return c.taobao.enabled and bool(c.taobao.sid and c.taobao.pid)
    if platform == "pdd":
        return c.pdd.enabled and pdd_ready(s)
    return False


def allowed_domain(s, url):
    """在放行名单里的网站（银行、运营商、政务……），链接原样发。"""
    host = urlsplit(url if "://" in url else "https://" + url).hostname or ""
    host = host.lower()
    return any(host == d or host.endswith("." + d) for d in s.filter.own.allow_domains)


def strip_not_ours(s, text):
    """转链前：去掉肯定转不成自己的链接和口令。返回 (新正文, 去掉了几个)。"""
    tb_ok = platform_ready(s, "taobao")

    def bad(m):
        value = m.group(0)
        if m.group("tkl"):
            return not tb_ok
        if allowed_domain(s, value):
            return False
        if m.group("bare"):
            return True    # 省掉了 https:// 的电商短链已经补全了，还是裸网址的都是别的网站
        platform = platform_of(value)
        return not (platform and platform_ready(s, platform))
    return remove_entries(text, ENTRY_RE, bad)


def remove_values(text, values):
    """去掉正文里这些链接 / 口令（转链后用）。"""
    values = set(values)
    if not values:
        return text, 0
    pattern = re.compile(f"(?:{URL_RE.pattern})|(?:{TKL_TEXT_RE.pattern})")
    return remove_entries(text, pattern, lambda m: m.group(0).rstrip(".,;:!?)*") in values or m.group(0) in values)


def has_entry(text):
    """还有没有能用的入口（链接或口令）。只看真的链接 / 口令，「小程序：」这类字样不算。"""
    return bool(URL_RE.search(text or "") or TKL_TEXT_RE.search(text or ""))
