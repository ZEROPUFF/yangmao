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


# ---- 管理台「关键词分组」文本框和 rules 之间的转换 ----
# 文本框只能表达「名字:关键词」，没有关键词的规则（例如只按分类+价格筛的）不在文本框里显示，保存时原样保留。

def rules_as_groups(rules):
    return [{"name": r.name, "keywords": list(r.match.any_keywords)} for r in rules if r.match.any_keywords]


def parse_groups_text(text):
    """解析「分组名:关键词1,关键词2」每行一组的文本。"""
    groups = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        name, _, rest = line.replace("：", ":").partition(":")
        kws = [k.strip() for k in rest.replace("，", ",").split(",") if k.strip()]
        if name.strip() and kws:
            groups.append({"name": name.strip(), "keywords": kws})
    return groups


def clean_groups(groups):
    """校验管理台提交的 [{name, keywords}]，丢掉不完整的项。"""
    out = []
    for g in groups or []:
        if not isinstance(g, dict):
            continue
        name = str(g.get("name") or "").strip()
        kws = [str(k).strip() for k in (g.get("keywords") or []) if str(k).strip()]
        if name and kws:
            out.append({"name": name, "keywords": kws})
    return out


def merge_groups_into_rules(rules, groups):
    """用管理台的分组列表更新 rules（dict 形式）。
    同名规则只替换关键词、保留其他设置；新名字新建规则；
    文本框里能看到却被删掉的规则删除；文本框里看不到的（无关键词）规则原样保留在原位置。"""
    by_name = {g["name"]: g for g in groups}
    out, used = [], set()
    for old in rules:
        kws = (old.get("match") or {}).get("any_keywords") or []
        name = old.get("name")
        if not kws:
            out.append(old)
        elif name in by_name:
            rule = dict(old)
            rule["match"] = {**(old.get("match") or {}), "any_keywords": by_name[name]["keywords"]}
            out.append(rule)
            used.add(name)
    # 新增的规则按文本框里的相对顺序插到最后
    for g in groups:
        if g["name"] not in used and not any(r.get("name") == g["name"] for r in out):
            out.append({"name": g["name"], "match": {"any_keywords": g["keywords"]}})
    return out
