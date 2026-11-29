"""运行状态（只在内存里，重启清零），供管理台概览页读取。"""

import time
from dataclasses import dataclass, field


@dataclass
class AppState:
    started_at: float = field(default_factory=time.time)
    ws_online: bool = False
    last_poll_at: float = 0
    last_poll_sent: int = 0
    last_error: str = ""
