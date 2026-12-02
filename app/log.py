"""日志：同时打印到窗口和写入 forwarder.log，管理台「日志」页读的就是这个文件。

- forwarder.log 超过 MAX_BYTES 就改名成 forwarder.log.1（原来的 .1 变 .2……），最多留 BACKUPS 个旧文件；
- 处理某条线报期间写的日志，还会顺手记进这条线报的处理记录（见 trace()），存到 data.db，数据页能按线报查看。
"""

import contextvars
import os
import threading
import time
from contextlib import contextmanager

from .paths import LOG_PATH

MAX_BYTES = 2 * 1024 * 1024   # 单个日志文件最大 2 MB
BACKUPS = 5                   # 最多留 5 个旧文件（forwarder.log.1 ~ .5）
TAIL_BYTES = 512 * 1024       # 日志页只读文件末尾这么多字节

_lock = threading.Lock()
# 当前正在处理的线报的日志列表；不在处理线报时为 None
_trace = contextvars.ContextVar("trace", default=None)


def log(msg):
    now = time.time()
    line = time.strftime("%Y-%m-%d %H:%M:%S ", time.localtime(now)) + str(msg)
    events = _trace.get()
    if events is not None:
        events.append([round(now, 3), str(msg)])
    with _lock:
        try:
            print(line, flush=True)
        except UnicodeEncodeError:   # 窗口编码是 GBK 时打印 emoji 会出错：换成问号打印，文件里照样是原文
            enc = getattr(__import__("sys").stdout, "encoding", None) or "ascii"
            print(line.encode(enc, "replace").decode(enc, "replace"), flush=True)
        except Exception:  # noqa: BLE001  打印不出来不影响写文件
            pass
        try:
            _rotate_if_big()
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


@contextmanager
def trace():
    """with trace() as events: 期间 log() 写的每一行也追加到 events（[时间戳, 内容]）。"""
    events = []
    token = _trace.set(events)
    try:
        yield events
    finally:
        _trace.reset(token)


def _rotate_if_big():
    try:
        if os.path.getsize(LOG_PATH) < MAX_BYTES:
            return
    except OSError:
        return
    for i in range(BACKUPS - 1, 0, -1):
        src = f"{LOG_PATH}.{i}"
        if os.path.exists(src):
            os.replace(src, f"{LOG_PATH}.{i + 1}")
    os.replace(LOG_PATH, LOG_PATH + ".1")


def read_logs(n=200):
    """最近 n 行。只读文件末尾，文件再大也不慢。"""
    try:
        with open(LOG_PATH, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - TAIL_BYTES))
            data = f.read()
    except OSError:
        return ""
    lines = data.decode("utf-8", "replace").splitlines(keepends=True)
    if size > TAIL_BYTES and lines:
        lines = lines[1:]   # 第一行多半是从中间截断的
    return "".join(lines[-n:])


def clear_logs():
    """清空当前日志文件（旧的 forwarder.log.1 ~ .5 不动）。"""
    with _lock:
        try:
            open(LOG_PATH, "w", encoding="utf-8").close()
        except OSError:
            pass
