"""持久化数据（data.db，SQLite）。

cursors 表：每个来源各自的拉取进度，例如线报酷记的是「已处理到的文章 id」。
sent 表：发送成功的记录，去重时拿来比对；只保留最近 7 天。
"""

import json
import os
import sqlite3
import threading
import time

from .log import log
from .paths import DB_PATH, LEGACY_SEEN_PATH


class Store:
    def __init__(self, path=DB_PATH):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS cursors ("
            " source TEXT PRIMARY KEY, cursor TEXT NOT NULL, updated_at REAL NOT NULL)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS sent ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, source_id TEXT NOT NULL,"
            " rule TEXT NOT NULL, title TEXT NOT NULL, fingerprint TEXT NOT NULL, sent_at REAL NOT NULL)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS sent_at_idx ON sent (sent_at)")
        self._db.commit()
        self._migrate_legacy_seen()

    def get_cursor(self, source):
        with self._lock:
            row = self._db.execute("SELECT cursor FROM cursors WHERE source = ?", (source,)).fetchone()
        return row[0] if row else None

    def set_cursor(self, source, cursor):
        with self._lock:
            self._db.execute(
                "INSERT INTO cursors (source, cursor, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(source) DO UPDATE SET cursor = excluded.cursor, updated_at = excluded.updated_at",
                (source, str(cursor), time.time()),
            )
            self._db.commit()

    KEEP_SENT_SECONDS = 7 * 86400

    def add_sent(self, source, source_id, rule, title, fingerprint, sent_at=None):
        now = time.time()
        with self._lock:
            self._db.execute(
                "INSERT INTO sent (source, source_id, rule, title, fingerprint, sent_at) VALUES (?, ?, ?, ?, ?, ?)",
                (source, str(source_id), rule, title, fingerprint, sent_at or now),
            )
            self._db.execute("DELETE FROM sent WHERE sent_at < ?", (now - self.KEEP_SENT_SECONDS,))
            self._db.commit()

    def recent_sent(self, since):
        """since 之后发送的记录：[(fingerprint, title, sent_at)]，新的在前。"""
        with self._lock:
            return self._db.execute(
                "SELECT fingerprint, title, sent_at FROM sent WHERE sent_at >= ? ORDER BY sent_at DESC",
                (since,),
            ).fetchall()

    # ---- 管理台「数据」页用，只读 ----

    def query_sent(self, q="", rule="", offset=0, limit=50):
        """发送记录分页查询，新的在前。q 按标题模糊匹配，rule 按规则名精确匹配。返回 (行列表, 总数, 规则名列表)。"""
        where, args = [], []
        if q:
            where.append("title LIKE ? ESCAPE '\\'")
            args.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        if rule:
            where.append("rule = ?")
            args.append(rule)
        cond = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            total = self._db.execute("SELECT COUNT(*) FROM sent" + cond, args).fetchone()[0]
            rows = self._db.execute(
                "SELECT id, source, source_id, rule, title, fingerprint, sent_at FROM sent" + cond +
                " ORDER BY sent_at DESC LIMIT ? OFFSET ?", [*args, limit, offset],
            ).fetchall()
            rules = [r[0] for r in self._db.execute("SELECT DISTINCT rule FROM sent ORDER BY rule")]
        keys = ("id", "source", "source_id", "rule", "title", "fingerprint", "sent_at")
        return [dict(zip(keys, r)) for r in rows], total, rules

    def list_cursors(self):
        with self._lock:
            rows = self._db.execute("SELECT source, cursor, updated_at FROM cursors ORDER BY source").fetchall()
        return [{"source": s, "cursor": c, "updated_at": t} for s, c, t in rows]

    def db_summary(self):
        """文件大小、各表行数、发送记录最早 / 最晚时间。"""
        with self._lock:
            sent_n, first, last = self._db.execute("SELECT COUNT(*), MIN(sent_at), MAX(sent_at) FROM sent").fetchone()
            cur_n = self._db.execute("SELECT COUNT(*) FROM cursors").fetchone()[0]
        try:
            size = os.path.getsize(DB_PATH)
        except OSError:
            size = 0
        return {"path": DB_PATH, "size": size, "sent": sent_n, "cursors": cur_n, "first_sent": first, "last_sent": last,
                "keep_days": self.KEEP_SENT_SECONDS // 86400}

    def close(self):
        with self._lock:
            self._db.close()

    def _migrate_legacy_seen(self):
        """v2 的 seen.json 里存着线报酷的 last_id，搬进来避免升级后重新从头记。"""
        if self.get_cursor("xianbao_fun") is not None or not os.path.exists(LEGACY_SEEN_PATH):
            return
        try:
            with open(LEGACY_SEEN_PATH, encoding="utf-8") as f:
                last_id = int(json.load(f).get("last_id", 0))
        except (OSError, ValueError, AttributeError):
            return
        if last_id > 0:
            self.set_cursor("xianbao_fun", last_id)
            log(f"已从 seen.json 迁移线报酷进度: last_id={last_id}")
