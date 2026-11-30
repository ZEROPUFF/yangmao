"""来源：线报酷 new.xianbao.fun 官方公开只读 API（免密钥）。

进度 = 已处理到的文章 id，只推这之后的新文章。
列表接口不带图片；要发出去的线报再请求一次原帖页面，取正文里的图。
"""

import html
import re
from urllib.parse import urljoin

from ..log import log
from .base import FetchResult, Item, PollSource

API_URL = "https://new.xianbao.fun/api/v1/articles?limit=30"
UA = {"User-Agent": "xianbao-forwarder/3.0"}
PAGE_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}

_IMG_RE = re.compile(r"<img\b[^>]*?\b(?:data-original|data-src|src)\s*=\s*\"([^\"]+)\"", re.I)
# 线报酷自己的图片代理返回 webp，QQ 不一定认；原图地址不带 Referer 也能下载，优先用原图
_SITE_PROXY_RE = re.compile(r"/plus/api/image\.php\?imgurl=(https?://.+)$")


def extract_post_images(page_html, page_url):
    """从原帖页面里取正文图片（article-content 到 xb-artfoot 之间），按出现顺序去重。"""
    start = page_html.find('class="article-content')
    if start < 0:
        return []
    end = page_html.find('class="xb-artfoot', start)
    body = page_html[start:end if end > 0 else None]
    out = []
    for src in _IMG_RE.findall(body):
        url = urljoin(page_url, html.unescape(src.strip()))
        if not url.startswith("http") or url.lower().endswith((".svg", ".gif")):
            continue
        m = _SITE_PROXY_RE.search(url)
        if m:
            url = m.group(1)
        if url not in out:
            out.append(url)
    return out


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

    async def fetch_images(self, svc, item):
        if not item.url:
            return list(item.images)
        resp = await svc.http.get(item.url, headers=PAGE_UA, timeout=10)
        resp.raise_for_status()
        return extract_post_images(resp.text, str(resp.url))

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
