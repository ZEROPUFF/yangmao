"""持久化数据（data.db，SQLite）。

cursors 表：每个来源各自的拉取进度，例如线报酷记的是「已处理到的文章 id」。
sent 表：发送成功的记录，去重时拿来比对；只保留最近 7 天。
posts 表：每条线报的处理记录（发没发都记）：结果、原因、每个链接的转链结果、发出去的正文、处理期间的日志；
          保留天数在 config.json 的 storage.records_days。
"""

import json
import os
import sqlite3
import threading
import time

from .log import log
from .paths import DB_PATH, LEGACY_SEEN_PATH


POST_FIELDS = ("source", "source_id", "title", "url", "category", "rule", "kind", "code", "reason", "detail",
               "raw", "text", "links", "events", "goods_main", "goods_sub", "price", "price_per_unit", "classify_by",
               "price_verdict", "urgent_pushed")
# posts 表后来加的列：旧库启动时自动补上
_POST_EXTRA_COLUMNS = {"goods_main": "TEXT", "goods_sub": "TEXT", "price": "REAL", "price_per_unit": "INTEGER",
                       "classify_by": "TEXT", "price_verdict": "TEXT", "urgent_pushed": "INTEGER"}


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
        # 每条线报一行处理记录（发没发都记）。同一条重试时（未捕获群、发送失败）更新这一行，attempts 加一
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS posts ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, source_id TEXT NOT NULL,"
            " title TEXT NOT NULL, url TEXT, category TEXT, rule TEXT, kind TEXT NOT NULL, code TEXT NOT NULL,"
            " reason TEXT, detail TEXT, raw TEXT, text TEXT, links TEXT, events TEXT,"
            " attempts INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL, updated_at REAL NOT NULL,"
            " UNIQUE (source, source_id))"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS posts_updated_idx ON posts (updated_at)")
        have = {r[1] for r in self._db.execute("PRAGMA table_info(posts)")}
        for col, typ in _POST_EXTRA_COLUMNS.items():
            if col not in have:
                self._db.execute(f"ALTER TABLE posts ADD COLUMN {col} {typ}")
        # 汇总模式下攒着的线报：编号（A01…）、发汇总的时间、群友来要时转好的消息（缓存）
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS digest ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL, day TEXT NOT NULL,"
            " source TEXT NOT NULL, source_id TEXT NOT NULL, title TEXT NOT NULL, text TEXT, url TEXT, images TEXT,"
            " rule TEXT, label TEXT, goods_main TEXT, goods_sub TEXT, price REAL, price_per_unit INTEGER,"
            " created_at REAL NOT NULL, digest_at REAL, reply_text TEXT, reply_md TEXT, reply_at REAL,"
            " requests INTEGER NOT NULL DEFAULT 0)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS digest_code_idx ON digest (code, created_at)")
        # 机器人见过的群（openid 是 QQ 给的乱码，看不出是哪个群，靠最近一条 @ 消息的内容和时间认）
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS groups ("
            " openid TEXT PRIMARY KEY, first_at REAL NOT NULL, last_at REAL NOT NULL, last_event TEXT,"
            " last_text TEXT, last_text_at REAL, events INTEGER NOT NULL DEFAULT 0)"
        )
        # 每条线报发到了哪些群：发报群和直发群各记各的。发报群发送失败重试时，已经发过的直发群不再重发；
        # 管理台按群统计今天发了几条。只保留 7 天
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS deliveries (target TEXT NOT NULL, source TEXT NOT NULL, source_id TEXT NOT NULL,"
            " at REAL NOT NULL, PRIMARY KEY (target, source, source_id))"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS deliveries_at_idx ON deliveries (target, at)")
        # 微信版文案：管理台「微信」页复制用；push 记推到企业微信群机器人的结果。只保留 7 天
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS wechat_outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,"
            " title TEXT NOT NULL, text TEXT NOT NULL, created_at REAL NOT NULL, push TEXT, pushed_at REAL)"
        )
        # 杂项键值：定时推送的领券链接缓存、每段上次发送的日期、轮换到第几个版本
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL)"
        )
        self._db.commit()
        self._last_cleanup = 0
        self._migrate_legacy_seen()

    def kv_get(self, key, default=None):
        """返回 (值, 更新时间)；没有返回 (default, 0)。值按 JSON 存取。"""
        with self._lock:
            row = self._db.execute("SELECT value, updated_at FROM kv WHERE key = ?", (key,)).fetchone()
        if not row:
            return default, 0
        try:
            return json.loads(row[0]), row[1]
        except ValueError:
            return default, 0

    def kv_set(self, key, value):
        with self._lock:
            self._db.execute(
                "INSERT INTO kv (key, value, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (key, json.dumps(value, ensure_ascii=False), time.time()),
            )
            self._db.commit()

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

    def recent_good_posts(self, since):
        """since 之后发出去或进了汇总的线报（时段选品的候选），新的在前。"""
        with self._lock:
            cur = self._db.execute(
                "SELECT id, source, source_id, title, raw, price, price_per_unit, goods_main, goods_sub, created_at"
                " FROM posts WHERE code IN ('sent', 'queued') AND COALESCE(urgent_pushed, 0) = 0 AND created_at >= ?"
                " ORDER BY created_at DESC", (since,))
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    # ---- 处理记录 ----

    def save_post(self, rec, keep_days=30):
        """写入 / 更新一条线报的处理记录。rec 的键见 POST_FIELDS；links、events 是列表，存成 JSON。
        每小时顺手删一次超过 keep_days 天的旧记录。"""
        now = time.time()
        values = {k: rec.get(k) for k in POST_FIELDS}
        values["links"] = json.dumps(rec.get("links") or [], ensure_ascii=False)
        values["events"] = json.dumps(rec.get("events") or [], ensure_ascii=False)
        cols = ", ".join(POST_FIELDS)
        marks = ", ".join("?" for _ in POST_FIELDS)
        updates = ", ".join(f"{k} = excluded.{k}" for k in POST_FIELDS if k not in ("source", "source_id"))
        with self._lock:
            self._db.execute(
                f"INSERT INTO posts ({cols}, attempts, created_at, updated_at) VALUES ({marks}, 1, ?, ?)"
                f" ON CONFLICT(source, source_id) DO UPDATE SET {updates},"
                " attempts = posts.attempts + 1, updated_at = excluded.updated_at",
                [*(values[k] for k in POST_FIELDS), now, now],
            )
            if now - self._last_cleanup > 3600:
                self._last_cleanup = now
                self._db.execute("DELETE FROM posts WHERE updated_at < ?", (now - keep_days * 86400,))
            self._db.commit()

    def query_posts(self, q="", code="", offset=0, limit=50):
        """处理记录分页查询，新的在前。q 按标题或编号模糊匹配，code 按结果代号筛选（"problem" = 转链有失败的）。
        返回 (行列表, 总数, {代号: 条数})。列表不带原文、正文和日志，看详情用 get_post()。"""
        where, args = [], []
        if q:
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(title LIKE ? ESCAPE '\\' OR source_id LIKE ? ESCAPE '\\')")
            args += [like, like]
        if code == "convert_fail":
            where.append("links LIKE '%\"ok\": false%'")
        elif code:
            where.append("code = ?")
            args.append(code)
        cond = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            total = self._db.execute("SELECT COUNT(*) FROM posts" + cond, args).fetchone()[0]
            rows = self._db.execute(
                "SELECT id, source, source_id, title, category, rule, kind, code, reason, links, attempts, updated_at"
                " FROM posts" + cond + " ORDER BY updated_at DESC LIMIT ? OFFSET ?", [*args, limit, offset],
            ).fetchall()
            codes = dict(self._db.execute("SELECT code, COUNT(*) FROM posts GROUP BY code").fetchall())
            codes["convert_fail"] = self._db.execute(
                "SELECT COUNT(*) FROM posts WHERE links LIKE '%\"ok\": false%'").fetchone()[0]
        keys = ("id", "source", "source_id", "title", "category", "rule", "kind", "code", "reason", "links",
                "attempts", "updated_at")
        out = []
        for r in rows:
            d = dict(zip(keys, r))
            d["links"] = json.loads(d["links"] or "[]")
            out.append(d)
        return out, total, codes

    # ---- 微信版文案 ----

    def add_wechat(self, kind, title, text):
        now = time.time()
        with self._lock:
            cur = self._db.execute("INSERT INTO wechat_outbox (kind, title, text, created_at) VALUES (?, ?, ?, ?)",
                                   (kind, title, text, now))
            self._db.execute("DELETE FROM wechat_outbox WHERE created_at < ?", (now - 7 * 86400,))
            self._db.commit()
            return cur.lastrowid

    def list_wechat(self, limit=100):
        with self._lock:
            cur = self._db.execute("SELECT id, kind, title, text, created_at, push, pushed_at FROM wechat_outbox"
                                   " ORDER BY id DESC LIMIT ?", (limit,))
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def get_wechat(self, item_id):
        rows = [r for r in self.list_wechat(1000) if r["id"] == item_id]
        return rows[0] if rows else None

    def set_wechat_push(self, item_id, result):
        with self._lock:
            self._db.execute("UPDATE wechat_outbox SET push = ?, pushed_at = ? WHERE id = ?", (result, time.time(), item_id))
            self._db.commit()

    # ---- 发到了哪些群 ----

    def delivered(self, target, source, source_id):
        with self._lock:
            return self._db.execute("SELECT 1 FROM deliveries WHERE target = ? AND source = ? AND source_id = ?",
                                    (target, source, str(source_id))).fetchone() is not None

    def mark_delivered(self, target, source, source_id):
        now = time.time()
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO deliveries (target, source, source_id, at) VALUES (?, ?, ?, ?)",
                             (target, source, str(source_id), now))
            self._db.execute("DELETE FROM deliveries WHERE at < ?", (now - 7 * 86400,))
            self._db.commit()

    def delivered_counts(self, since):
        """since 之后每个群发了几条线报：{openid: 条数}。"""
        with self._lock:
            return dict(self._db.execute(
                "SELECT target, COUNT(*) FROM deliveries WHERE at >= ? GROUP BY target", (since,)).fetchall())

    # ---- 群 ----

    def touch_group(self, openid, event, text=None):
        now = time.time()
        with self._lock:
            self._db.execute(
                "INSERT INTO groups (openid, first_at, last_at, last_event, events) VALUES (?, ?, ?, ?, 1)"
                " ON CONFLICT(openid) DO UPDATE SET last_at = excluded.last_at, last_event = excluded.last_event,"
                " events = groups.events + 1", (openid, now, now, event))
            if text is not None:
                self._db.execute("UPDATE groups SET last_text = ?, last_text_at = ? WHERE openid = ?",
                                 (text[:60], now, openid))
            self._db.commit()

    def list_groups(self):
        with self._lock:
            rows = self._db.execute(
                "SELECT openid, first_at, last_at, last_event, last_text, last_text_at, events FROM groups"
                " ORDER BY first_at").fetchall()
        keys = ("openid", "first_at", "last_at", "last_event", "last_text", "last_text_at", "events")
        return [dict(zip(keys, r)) for r in rows]

    # ---- 汇总 ----

    @staticmethod
    def _code(n):
        """当天第 n 条（从 0 开始）的编号：A01…A99，B01…B99……"""
        return chr(ord("A") + (n // 99) % 26) + f"{n % 99 + 1:02d}"

    def add_digest(self, rec):
        """攒一条线报，返回编号。编号每天 0 点从 A01 重新开始。"""
        now = time.time()
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        with self._lock:
            n = self._db.execute("SELECT COUNT(*) FROM digest WHERE day = ?", (day,)).fetchone()[0]
            code = self._code(n)
            self._db.execute(
                "INSERT INTO digest (code, day, source, source_id, title, text, url, images, rule, label,"
                " goods_main, goods_sub, price, price_per_unit, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (code, day, rec["source"], str(rec["source_id"]), rec["title"], rec.get("text") or "", rec.get("url"),
                 json.dumps(rec.get("images") or []), rec.get("rule") or "", rec.get("label") or "",
                 rec.get("goods_main"), rec.get("goods_sub"), rec.get("price"), 1 if rec.get("per_unit") else 0, now),
            )
            # 汇总只看最近 3 天，更早的删掉
            self._db.execute("DELETE FROM digest WHERE created_at < ?", (now - 3 * 86400,))
            self._db.commit()
        return code

    _DIGEST_COLS = ("id", "code", "source", "source_id", "title", "text", "url", "images", "rule", "label",
                    "goods_main", "goods_sub", "price", "price_per_unit", "created_at", "digest_at",
                    "reply_text", "reply_md", "reply_at", "requests")

    def _digest_rows(self, where, args):
        with self._lock:
            rows = self._db.execute(
                f"SELECT {', '.join(self._DIGEST_COLS)} FROM digest WHERE {where}", args).fetchall()
        out = []
        for r in rows:
            d = dict(zip(self._DIGEST_COLS, r))
            d["images"] = json.loads(d["images"] or "[]")
            d["per_unit"] = bool(d.pop("price_per_unit"))
            out.append(d)
        return out

    def pending_digest(self):
        """还没进过汇总的，按时间先后。"""
        return self._digest_rows("digest_at IS NULL ORDER BY created_at", ())

    def recent_digest(self, since):
        return self._digest_rows("created_at >= ? ORDER BY created_at DESC", (since,))

    def find_digest(self, code, since):
        """按编号找 since 之后最近的一条；没有返回 None。"""
        rows = self._digest_rows("code = ? AND created_at >= ? ORDER BY created_at DESC LIMIT 1", (code, since))
        return rows[0] if rows else None

    def mark_digest_sent(self, ids, at=None):
        at = at or time.time()
        with self._lock:
            self._db.executemany("UPDATE digest SET digest_at = ? WHERE id = ?", [(at, i) for i in ids])
            self._db.commit()

    def save_digest_reply(self, row_id, text, markdown):
        with self._lock:
            self._db.execute("UPDATE digest SET reply_text = ?, reply_md = ?, reply_at = ? WHERE id = ?",
                             (text, markdown, time.time(), row_id))
            self._db.commit()

    def count_digest_request(self, row_id):
        with self._lock:
            self._db.execute("UPDATE digest SET requests = requests + 1 WHERE id = ?", (row_id,))
            self._db.commit()

    def sent_for_stats(self, since):
        """统计面板用：since 之后发出去的线报 [{title, rule, at, goods_main, goods_sub, price, per_unit}]。
        以处理记录为准；处理记录里没有的（升级前发的，只在发送记录里）也算上，分类字段为空，由调用方按关键词补。"""
        with self._lock:
            posts = self._db.execute(
                "SELECT source, source_id, title, rule, updated_at, goods_main, goods_sub, price, price_per_unit"
                " FROM posts WHERE code IN ('sent', 'queued') AND updated_at >= ?", (since,)).fetchall()
            sent = self._db.execute(
                "SELECT source, source_id, title, rule, sent_at FROM sent WHERE sent_at >= ?", (since,)).fetchall()
            codes = dict(self._db.execute(
                "SELECT code, COUNT(*) FROM posts WHERE updated_at >= ? GROUP BY code", (since,)).fetchall())
        out, seen = [], set()
        for src, sid, title, rule, at, main, sub, price, per in posts:
            seen.add((src, sid))
            out.append({"title": title, "rule": rule, "at": at, "goods_main": main, "goods_sub": sub,
                        "price": price, "per_unit": bool(per)})
        for src, sid, title, rule, at in sent:
            if (src, sid) not in seen:
                seen.add((src, sid))
                out.append({"title": title, "rule": rule, "at": at, "goods_main": None, "goods_sub": None,
                            "price": None, "per_unit": False})
        return out, codes

    def get_post(self, post_id):
        with self._lock:
            cur = self._db.execute("SELECT * FROM posts WHERE id = ?", (post_id,))
            row = cur.fetchone()
            names = [c[0] for c in cur.description]
        if not row:
            return None
        d = dict(zip(names, row))
        d["links"] = json.loads(d["links"] or "[]")
        d["events"] = json.loads(d["events"] or "[]")
        return d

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
            posts_n, posts_first = self._db.execute("SELECT COUNT(*), MIN(created_at) FROM posts").fetchone()
        try:
            size = os.path.getsize(DB_PATH)
        except OSError:
            size = 0
        return {"path": DB_PATH, "size": size, "sent": sent_n, "cursors": cur_n, "first_sent": first, "last_sent": last,
                "keep_days": self.KEEP_SENT_SECONDS // 86400, "posts": posts_n, "first_post": posts_first}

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
