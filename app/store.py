"""持久化数据（data.db，SQLite）。

cursors 表：每个来源各自的拉取进度，例如线报酷记的是「已处理到的文章 id」。
以后做跨来源去重时，在这里加一张已发送记录表即可。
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
