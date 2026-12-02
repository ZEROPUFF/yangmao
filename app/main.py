"""程序入口：组装各个部件，启动管理台、WebSocket 网关和各来源的轮询。"""

import asyncio
import os
from contextlib import asynccontextmanager

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .api.admin import router as admin_router
from .digest import DigestSender
from .log import log
from .paths import ADMIN_DIST_DIR
from .pipeline import Pipeline
from .qq.api import QQClient, TokenManager
from .qq.gateway import run_gateway
from .schedule import ScheduleRunner
from .scheduler import Scheduler
from .services import Services
from .settings import ConfigError, ConfigStore
from .sources import build_poll_sources
from .sources.push import router as push_router
from .state import AppState
from .store import Store


def create_app(config: ConfigStore) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        http = httpx.AsyncClient(follow_redirects=True, timeout=20)
        store = Store()
        tokens = TokenManager(http, config)
        sources = build_poll_sources(config.get())
        svc = Services(
            config=config, state=AppState(), store=store, http=http,
            tokens=tokens, qq=QQClient(http, tokens), sources={src.id: src for src in sources},
        )
        scheduler = Scheduler(svc, Pipeline(), sources)
        digest = DigestSender(svc)
        pushes = ScheduleRunner(svc)
        app.state.svc = svc
        app.state.scheduler = scheduler
        app.state.digest = digest
        app.state.pushes = pushes
        tasks = [asyncio.create_task(run_gateway(svc, tokens)), asyncio.create_task(digest.run()),
                 asyncio.create_task(pushes.run()), *scheduler.start()]
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await http.aclose()
            store.close()

    app = FastAPI(title="线报小助手", lifespan=lifespan)
    app.include_router(admin_router)
    app.include_router(push_router)
    # 管理台打包后的 js / css（文件名带内容哈希，可以放心长期缓存）
    if os.path.isdir(ADMIN_DIST_DIR):
        app.mount("/ui", StaticFiles(directory=ADMIN_DIST_DIR), name="ui")
    return app


def _pause_exit(msg):
    print(msg)
    try:
        input("按回车退出")
    except EOFError:
        pass


def run():
    try:
        config = ConfigStore()
    except ConfigError as e:
        return _pause_exit(str(e))
    s = config.get()
    if not s.qq.app_id or not s.qq.app_secret:
        return _pause_exit("config.json 里还没填 qq.app_id / qq.app_secret，先填好再启动。")
    log(f"管理台已启动: http://{s.server.host}:{s.server.port}/ （/push 接口也在这个端口）")
    uvicorn.run(create_app(config), host=s.server.host, port=s.server.port, log_level="warning")
