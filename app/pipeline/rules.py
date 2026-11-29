"""规则匹配引擎。

规则写在 config.json 的 rules 里，按顺序匹配，第一条命中的生效。
要支持新的匹配条件：在 settings.RuleMatch 加字段，再在 rule_matches() 里加判断。
"""


def rule_matches(rule, item):
    """返回命中的关键词；不命中返回 None。"""
    if not rule.enabled:
        return None
    m = rule.match
    if m.sources and item.source not in m.sources:
        return None
    text = (item.title or "") + "\n" + (item.text or "")
    if any(kw and kw in text for kw in m.none_keywords):
        return None
    for kw in m.any_keywords:
        if kw and kw in text:
            return kw
    return None


def match_rules(rules, item):
    """返回 (命中的规则, 命中的关键词)；都不命中返回 (None, None)。"""
    for rule in rules:
        kw = rule_matches(rule, item)
        if kw:
            return rule, kw
    return None, None


# ---- 管理台「关键词分组」文本框和 rules 之间的转换 ----

def rules_as_groups(rules):
    return [{"name": r.name, "keywords": list(r.match.any_keywords)} for r in rules]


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
    同名规则只替换关键词、保留其他设置；新名字新建规则；列表里没有的规则删除。"""
    by_name = {r.get("name"): r for r in rules}
    out = []
    for g in groups:
        old = by_name.get(g["name"])
        if old:
            rule = dict(old)
            rule["match"] = {**(old.get("match") or {}), "any_keywords": g["keywords"]}
        else:
            rule = {"name": g["name"], "match": {"any_keywords": g["keywords"]}}
        out.append(rule)
    return out
