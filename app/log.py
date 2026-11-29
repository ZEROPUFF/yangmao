"""日志：同时打印到窗口和写入 forwarder.log，管理台「日志」页读的就是这个文件。"""

import threading
import time

from .paths import LOG_PATH

_lock = threading.Lock()


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg)
    with _lock:
        print(line, flush=True)
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


def read_logs(n=200):
    try:
        with open(LOG_PATH, encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except OSError:
        return ""


def clear_logs():
    with _lock:
        try:
            open(LOG_PATH, "w", encoding="utf-8").close()
        except OSError:
            pass
