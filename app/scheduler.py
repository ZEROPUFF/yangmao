"""调度器：每个定时来源一个独立循环，互不影响；某个来源出错只影响它自己。"""

import asyncio
import time

from .log import log


class Scheduler:
    def __init__(self, svc, pipeline, sources):
        self.svc = svc
        self.pipeline = pipeline
        self.sources = sources
        # 同一来源同一时间只跑一轮，避免「立即拉取」和定时轮询撞车导致重复发送
        self._locks = {src.id: asyncio.Lock() for src in sources}

    def start(self):
        return [asyncio.create_task(self._loop(src)) for src in self.sources]

    def _source_cfg(self, src):
        for cfg in self.svc.config.get().sources.items:
            if cfg.id == src.id:
                return cfg
        return None

    def _interval(self, src):
        cfg = self._source_cfg(src)
        seconds = (cfg.interval if cfg and cfg.interval else None) or self.svc.config.get().sources.poll_seconds
        return max(10, int(seconds or 60))

    async def poll_source(self, src):
        """跑一轮：拉新内容，逐条过流水线。返回发送条数。"""
        async with self._locks[src.id]:
            svc = self.svc
            settings = svc.config.get()
            result = await src.fetch(svc, svc.store.get_cursor(src.id))
            svc.state.last_poll_at = time.time()
            if result.baseline is not None:
                svc.store.set_cursor(src.id, result.baseline)
                return 0
            sent = 0
            for item in result.items:
                outcome = await self.pipeline.process(item, svc, settings)
                svc.state.record(item, outcome)
                self._save_record(item, outcome, settings)
                if outcome.kind == "halted":
                    return sent
                if outcome.kind == "sent":
                    sent += 1
                svc.store.set_cursor(src.id, item.cursor)
            svc.state.last_poll_sent = sent
            return sent

    def _save_record(self, item, outcome, settings):
        """处理记录存进 data.db（数据页「处理记录」）。存失败只写日志，不影响转发。"""
        try:
            self.svc.store.save_post({
                "source": item.source, "source_id": str(item.source_id), "title": item.title, "url": item.url,
                "category": item.category, "rule": outcome.rule, "kind": outcome.kind,
                "code": outcome.code or outcome.kind, "reason": outcome.reason, "detail": outcome.detail,
                "raw": (outcome.raw or item.text or "")[:6000], "text": outcome.text,
                "links": outcome.link_details, "events": outcome.events,
                "goods_main": outcome.goods.get("main"), "goods_sub": outcome.goods.get("sub"),
                "price": outcome.goods.get("price"), "price_per_unit": 1 if outcome.goods.get("per_unit") else 0,
                "classify_by": outcome.goods.get("by"),
                "price_verdict": outcome.price_verdict, "urgent_pushed": 1 if outcome.urgent_pushed else 0,
            }, keep_days=settings.storage.records_days)
        except Exception as e:  # noqa: BLE001
            log(f"{item.ref} 处理记录写入 data.db 失败: {type(e).__name__}: {e}")

    async def poll_all_once(self):
        for src in self.sources:
            cfg = self._source_cfg(src)
            if cfg is None or not cfg.enabled:
                continue
            try:
                await self.poll_source(src)
            except Exception as e:
                self.svc.state.last_error = f"{src.name}: {e}"
                log(f"「{src.name}」轮询异常: {e}")

    async def _loop(self, src):
        log(f"「{src.name}」轮询已启动")
        while True:
            cfg = self._source_cfg(src)
            if cfg is not None and cfg.enabled:
                try:
                    await self.poll_source(src)
                    self.svc.state.last_error = ""
                except Exception as e:
                    self.svc.state.last_error = f"{src.name}: {e}"
                    log(f"「{src.name}」轮询异常: {e}")
            await asyncio.sleep(self._interval(src))
