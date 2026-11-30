"""去重：和最近发过的线报比标题，相似就不发。

比较的是「指纹」：标题去掉空格、标点、表情后的文字（在变体还原之后，所以「红苞」和「红包」算一样）。
两个指纹按顺序能对上的字数，占较短那个的比例 ≥ similarity 就算重复（阈值见 config.json 的 dedupe）。例如：
  「招行红包2000份手慢无」和「招行红包2000份930开」：对上 10 字 / 较短 11 字 = 0.91，重复；
  「瑞幸认免」和「瑞幸认免单试试看小概率」：4 / 4 = 1.0，重复。
较短的指纹不到 min_chars 个字时，只有完全相同才算重复，避免「京东」这类短标题误伤。
较短标题里的数字必须都在较长标题里出现，所以「云闪付20红包」和「云闪付10元红包」不算重复。
只和发送成功的记录比；被跳过、被 AI 拒掉的不算。
"""

import re
import time
from difflib import SequenceMatcher

from ..context import Skip, Step

_NON_WORD_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")


def fingerprint(title):
    return _NON_WORD_RE.sub("", (title or "").lower())


def overlap(a, b):
    """按顺序能对上的字数 / 较短那个的字数。"""
    matched = sum(block.size for block in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return matched / min(len(a), len(b))


_NUM_RE = re.compile(r"\d+")


def is_duplicate(fp, other, cfg):
    if not fp or not other:
        return False
    if fp == other:
        return True
    short, long_ = sorted((fp, other), key=len)
    if len(short) < cfg.min_chars:
        return False
    # 数字不一样基本就是不同的活动（20 元红包和 10 元红包、1.7 元和 2.5 元）：
    # 较短标题里的每个数字都要在较长标题里出现过
    if not set(_NUM_RE.findall(short)) <= set(_NUM_RE.findall(long_)):
        return False
    return overlap(short, long_) >= cfg.similarity


def find_duplicate(store, title, cfg, now=None):
    """返回 (之前发过的标题, 多少分钟前)；没有重复返回 None。"""
    now = now or time.time()
    fp = fingerprint(title)
    for other_fp, other_title, sent_at in store.recent_sent(now - cfg.window_hours * 3600):
        if is_duplicate(fp, other_fp, cfg):
            return other_title, int((now - sent_at) / 60)
    return None


def record_sent(store, ctx):
    item = ctx.item
    store.add_sent(item.source, item.source_id, ctx.rule.name, item.title, fingerprint(item.title))


class Dedupe(Step):
    """放在 AI 审核和转链之前，重复的不浪费调用。"""

    name = "dedupe"

    async def run(self, ctx, svc):
        cfg = ctx.settings.filter.dedupe
        if not cfg.enabled:
            return None
        dup = find_duplicate(svc.store, ctx.item.title, cfg)
        if dup:
            title, minutes = dup
            return Skip(f"{ctx.item.ref}「{ctx.item.title[:30]}」和 {minutes} 分钟前发过的「{title[:30]}」重复，跳过",
                        code="duplicate")
        return None
