"""运行时共享的依赖，启动时组装一次，传给来源、流水线步骤和管理台接口。"""

from dataclasses import dataclass

import httpx

from .qq.api import QQClient, TokenManager
from .settings import ConfigStore
from .state import AppState
from .store import Store


@dataclass
class Services:
    config: ConfigStore
    state: AppState
    store: Store
    http: httpx.AsyncClient
    tokens: TokenManager
    qq: QQClient
