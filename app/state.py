"""运行状态（只在内存里，重启清零），供管理台概览页读取。"""

import time
from collections import Counter, deque
from dataclasses import dataclass, field


@dataclass
class AppState:
    started_at: float = field(default_factory=time.time)
    ws_online: bool = False
    last_poll_at: float = 0
    last_poll_sent: int = 0
    last_error: str = ""
    # 启动以来各种处理结果的条数（键是 OUTCOME_LABELS 里的代号），以及拉到的线报总数
    counters: Counter = field(default_factory=Counter)
    fetched: int = 0
    # 最近命中了规则的线报（没命中规则的太多，不记）
    recent: deque = field(default_factory=lambda: deque(maxlen=300))
    # 见过的来源分类及条数，管理台编辑规则时给提示
    categories: Counter = field(default_factory=Counter)
    # 已发送线报里电商链接的转链情况：平台 → {"ok": 成功数, "total": 总数}
    convert_stats: dict = field(default_factory=dict)

    def record(self, item, outcome):
        # 暂停类结果（未捕获群、发送失败）下一轮会重试同一条，不重复记
        if outcome.kind == "halted" and self.recent and self.recent[0]["ref"] == item.ref \
                and self.recent[0]["code"] == outcome.code:
            self.recent[0]["at"] = time.time()
            return
        self.fetched += 1
        self.counters[outcome.code or outcome.kind] += 1
        if item.category:
            self.categories[item.category] += 1
        if outcome.code == "no_rule":
            return
        links = getattr(outcome, "links", None) or []
        if outcome.code == "sent":
            for link in links:
                st = self.convert_stats.setdefault(link["platform"], {"ok": 0, "total": 0})
                st["total"] += 1
                st["ok"] += 1 if link["ok"] else 0
        self.recent.appendleft({
            "at": time.time(),
            "ref": item.ref,
            "source": item.source,
            "category": item.category,
            "title": item.title,
            "url": item.url,
            "rule": outcome.rule,
            "code": outcome.code,
            "reason": outcome.reason,
            "detail": outcome.detail,
            "text": outcome.text,
            "links": links,
        })
