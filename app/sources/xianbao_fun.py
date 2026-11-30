"""来源：线报酷 new.xianbao.fun 官方公开只读 API（免密钥）。

进度 = 已处理到的文章 id，只推这之后的新文章。
"""

from ..log import log
from .base import FetchResult, Item, PollSource

API_URL = "https://new.xianbao.fun/api/v1/articles?limit=30"
UA = {"User-Agent": "xianbao-forwarder/3.0"}


class XianbaoFunSource(PollSource):
    type = "xianbao_fun"

    async def fetch(self, svc, cursor):
        resp = await svc.http.get(API_URL, headers=UA, timeout=20)
        resp.raise_for_status()
        items = (resp.json().get("data") or {}).get("items") or []
        if not items:
            return FetchResult([])
        last_id = int(cursor or 0)
        newest_id = max(int(it["id"]) for it in items)
        if last_id == 0:
            # 首次运行只记下当前最新 id，不补发历史线报，避免一开局刷屏
            log(f"「{self.name}」首次运行：已记录最新 id {newest_id}，之后只推新线报")
            return FetchResult([], baseline=str(newest_id))
        fresh = sorted((it for it in items if int(it["id"]) > last_id), key=lambda it: int(it["id"]))
        return FetchResult([self._to_item(it) for it in fresh])

    def _to_item(self, it):
        return Item(
            source=self.id,
            source_id=str(it["id"]),
            title=(it.get("title") or "").strip(),
            text=it.get("excerpt") or "",
            cursor=str(it["id"]),
            category=((it.get("category") or {}).get("name") or "") if isinstance(it.get("category"), dict) else "",
            url=it.get("url"),
            raw=it,
        )
