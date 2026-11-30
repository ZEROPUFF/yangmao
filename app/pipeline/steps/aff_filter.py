"""别人的邀请 / aff：原帖带着别人的个人邀请码、推广链接时整条不发（设置见 config.json 的 filter.aff）。

判断依据是「链接」，不是「邀请」这个词：介绍「邀请好友各得一杯」这类活动玩法、但没贴任何人邀请链接的帖子照常发。
  1. 链接参数里有 inviteCode、inviter、aff、referral_code 这类参数且有值；
  2. 链接本身是邀请落地页（…/invited、…-fission-…）；
  3. 正文明确在推自己的码，例如「填我的邀请码 AB12CD」「用我的邀请链接」。
京东、淘宝链接会被换成自己的推广链接，不检查。
"""

import re
from urllib.parse import parse_qsl, urlsplit

from ...integrations.convert import JD_HOST_RE, TB_HOST_RE
from ..context import Skip, Step
from ..text import segment


def _params(url):
    """链接的参数，包括 # 后面那段里的（很多单页应用写成 …/#/home?inviteCode=…）。"""
    sp = urlsplit(url)
    pairs = parse_qsl(sp.query, keep_blank_values=True)
    if "?" in sp.fragment:
        pairs += parse_qsl(sp.fragment.split("?", 1)[1], keep_blank_values=True)
    return pairs


def find_aff(cfg, text):
    """返回命中的说明（给日志看），没有返回 None。"""
    names = {p.lower() for p in cfg.url_params}
    url_pats = [re.compile(p, re.I) for p in cfg.url_patterns]
    for kind, value in segment(text):
        if kind != "url" or JD_HOST_RE.search(value) or TB_HOST_RE.search(value):
            continue
        for k, v in _params(value):
            if k.lower() in names and v.strip():
                return f"链接带邀请参数 {k}=（{urlsplit(value).netloc}）"
        for pat in url_pats:
            if pat.search(value):
                return f"邀请落地页链接（{urlsplit(value).netloc}）"
    for p in cfg.text_patterns:
        m = re.search(p, text or "")
        if m:
            return f"正文推自己的码「{m.group(0)[:20]}」"
    return None


class AffFilter(Step):
    name = "aff_filter"

    async def run(self, ctx, svc):
        cfg = ctx.settings.filter.aff
        if not cfg.enabled:
            return None
        item = ctx.item
        why = find_aff(cfg, item.title + "\n" + item.text)
        if why:
            return Skip(f"{item.ref}「{item.title[:30]}」含别人的邀请链接，跳过：{why}", code="aff")
        return None
