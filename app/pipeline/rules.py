"""规则匹配引擎。

规则写在 config.json 的 rules 里，按顺序匹配，第一条命中的生效。
要支持新的匹配条件：在 settings.RuleMatch 加字段，再在 rule_matches() 里加判断。
"""

import re

PRICE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")


def title_price(title):
    """标题里的价格：取第一个「数字+元」（后面的常是「+0.09元淘金币」这类附加项）。没写价格返回 None。"""
    m = PRICE_RE.search(title or "")
    return float(m.group(1)) if m else None


def rule_matches(rule, item):
    """命中返回一个说明（命中的关键词，或「≤9.9元」「全部」这类），不命中返回 None。"""
    if not rule.enabled:
        return None
    m = rule.match
    if m.sources and item.source not in m.sources:
        return None
    if m.categories and item.category not in m.categories:
        return None
    if m.exclude_categories and item.category in m.exclude_categories:
        return None
    text = item.title or ""
    if m.scope == "all":
        text += "\n" + (item.text or "")
    if any(kw and kw in text for kw in m.none_keywords):
        return None
    hit = None
    if m.any_keywords:
        hit = next((kw for kw in m.any_keywords if kw and kw in text), None)
        if hit is None:
            return None
    if m.max_price is not None:
        price = title_price(item.title)
        if price is None or price > m.max_price:
            return None
        hit = hit or f"≤{m.max_price:g}元"
    return hit or "全部"


def match_rules(rules, item):
    """返回 (命中的规则, 命中说明)；都不命中返回 (None, None)。"""
    for rule in rules:
        hit = rule_matches(rule, item)
        if hit:
            return rule, hit
    return None, None
