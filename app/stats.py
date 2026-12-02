"""统计面板：已发送线报按商品类别、价格、时间汇总。数据量小（一天几百条），直接在 Python 里算。"""

import time
from collections import Counter, defaultdict
from datetime import datetime

from .pipeline.classify import UNKNOWN, classify_by_keywords, parse_price
from .pipeline.unitprice import unit_price

PRICE_BUCKETS = [(1, "1 元以下"), (3, "1–3 元"), (5, "3–5 元"), (10, "5–10 元"), (None, "10 元以上")]
PERK = "羊毛福利"


def _since(days):
    """days=1 表示今天 0 点起，其余是往前推 days 天。"""
    if days <= 1:
        now = datetime.now()
        return datetime(now.year, now.month, now.day).timestamp()
    return time.time() - days * 86400


def _bucket(price):
    for limit, label in PRICE_BUCKETS:
        if limit is None or price < limit:
            return label
    return PRICE_BUCKETS[-1][1]


def _round(x):
    return round(x, 2) if x is not None else None


def build_stats(store, days):
    since = _since(days)
    rows, codes = store.sent_for_stats(since)
    for r in rows:
        if not r["goods_main"]:   # 升级前的记录：按关键词补分类（不问 AI）
            r["goods_main"], r["goods_sub"] = classify_by_keywords(r["title"]) or (UNKNOWN, UNKNOWN)
        if r["price"] is None:
            r["price"], r["per_unit"] = parse_price(r["title"])

    mains, subs = defaultdict(list), defaultdict(list)
    for r in rows:
        mains[r["goods_main"]].append(r)
        subs[(r["goods_main"], r["goods_sub"])].append(r)

    def price_info(items):
        # 总价和单价没法放一起比，平均价、最低价只算总价；只有单价的品类就按单价算，标出来
        totals = [x for x in items if x["price"] is not None and not x["per_unit"]]
        units = [x for x in items if x["price"] is not None and x["per_unit"]]
        use, per = (totals, False) if totals else (units, True)
        if not use:
            return {"avg": None, "min": None, "min_title": "", "per_unit": False}
        cheapest = min(use, key=lambda x: x["price"])
        return {"avg": _round(sum(x["price"] for x in use) / len(use)), "min": cheapest["price"],
                "min_title": cheapest["title"], "per_unit": per}

    def unit_info(items):
        # 单价按出现最多的那个单位比（抽纸大多按「包」，个别按「卷」的不混进来）
        ups = [(x, unit_price(x["title"])) for x in items]
        ups = [(x, u) for x, u in ups if u]
        if not ups:
            return {"unit": "", "unit_avg": None, "unit_min": None, "unit_min_title": "", "unit_n": 0}
        unit = Counter(u["unit"] for _, u in ups).most_common(1)[0][0]
        same = [(x, u) for x, u in ups if u["unit"] == unit]
        cheapest = min(same, key=lambda p: p[1]["value"])
        return {"unit": unit, "unit_avg": _round(sum(u["value"] for _, u in same) / len(same)),
                "unit_min": _round(cheapest[1]["value"]), "unit_min_title": cheapest[0]["title"], "unit_n": len(same)}

    by_main = sorted(({"name": k, "count": len(v), **price_info(v)} for k, v in mains.items()),
                     key=lambda x: -x["count"])
    by_sub = sorted(({"main": m, "name": s, "count": len(v), **price_info(v), **unit_info(v),
                      "titles": [x["title"] for x in sorted(v, key=lambda x: -x["at"])[:20]]}
                     for (m, s), v in subs.items()), key=lambda x: -x["count"])

    goods = [r for r in rows if r["goods_main"] not in (PERK, UNKNOWN)]
    priced = [r for r in goods if r["price"] is not None and not r["per_unit"]]
    buckets = {label: 0 for _, label in PRICE_BUCKETS}
    for r in priced:
        buckets[_bucket(r["price"])] += 1

    hourly = [0] * 24
    daily = defaultdict(int)
    for r in rows:
        t = datetime.fromtimestamp(r["at"])
        hourly[t.hour] += 1
        daily[t.strftime("%m-%d")] += 1

    return {
        "days": days, "since": since,
        "total": len(rows),
        "goods": len(goods),
        "perk": len(mains.get(PERK, [])),
        "unknown": len(mains.get(UNKNOWN, [])),
        "avg_price": _round(sum(r["price"] for r in priced) / len(priced)) if priced else None,
        "priced": len(priced),
        "by_main": by_main,
        "by_sub": by_sub,
        "price_buckets": [{"label": k, "count": v} for k, v in buckets.items()],
        "hourly": hourly,
        "daily": [{"day": k, "count": v} for k, v in sorted(daily.items())],
        "unknown_titles": [r["title"] for r in sorted(mains.get(UNKNOWN, []), key=lambda x: -x["at"])[:30]],
        "codes": codes,   # 处理记录里各种结果的条数（升级前的没有）
    }
