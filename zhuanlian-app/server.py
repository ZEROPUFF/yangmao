"""线报转链小工具：在本机打开网页，贴一段线报，换成自己的推广链接，显示佣金和商品图。

转链代码直接用转发程序 app/ 里的（不复制一份），所以转发程序那边修了转链的 bug，这里也跟着好。
运行：双击 start.bat，或者 python server.py，然后打开 http://127.0.0.1:8765
配置：同目录下的 config.json（只在本机，已加入 .gitignore）。格式见 config.example.json。
"""

import asyncio
import json
import os
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("FORWARDER_REPO") or os.path.dirname(HERE)   # 转发程序所在目录（里面有 app/ 包）
PORT = 8765
os.environ.setdefault("FORWARDER_HOME", HERE)   # 日志写到本目录，不写进转发程序的 forwarder.log
sys.path.insert(0, REPO)

import httpx  # noqa: E402
from app.pipeline.context import PostContext, Skip  # noqa: E402
from app.pipeline.steps import AIReview, ConvertLinks, Layout, Normalize, Render  # noqa: E402
from app.pipeline.post_check import check_post  # noqa: E402
from app.pipeline.text import ENTRY_RE, add_scheme, tidy  # noqa: E402
from app.log import trace  # noqa: E402
from app.settings import Settings  # noqa: E402
from app.sources.base import Item  # noqa: E402


def load_settings():
    path = os.path.join(HERE, "config.json")
    if not os.path.exists(path):
        return Settings()
    with open(path, encoding="utf-8") as f:
        return Settings.model_validate(json.load(f))


# AI 审核的标准（小工具用，自己粘贴的线报）。格式要求由程序自动追加。
TOOL_REVIEW_PROMPT = (
    "你在审核一条线报是否写得清楚，能让人看懂怎么买。注意：正文里的网址已经被替换成「[链接]」这个占位符，"
    "出现「[链接]」就表示那里有一个真实的链接，不要因此判定没有链接。标准：\n"
    "1. 要能看出是什么商品，价格或优惠写清楚了；\n"
    "2. 「领」「拍」「下单」「加购」这类步骤后面要有对应的「[链接]」或口令；\n"
    "3. 只有「看图」「自己看」这种没有实际内容的，不通过。\n"
    "满足以上标准就 pass 为 true，否则为 false，理由写在 reason 里。"
)


async def convert(raw, base):
    """一段线报 → 转好的文字（QQ 版、微信版）、每个链接的结果、商品图和佣金。
    先过程序规则（不花钱），再 AI 审核，再转链，再 AI 排版（失败就用程序排版）。"""
    why = check_post(raw.strip().split("\n", 1)[0], raw)
    if why:
        return {"ok": False, "error": f"不转：{why}", "events": []}
    s = base.model_copy(deep=True)
    s.wechat.enabled = True            # 两个版本都出
    s.filter.own.search_codes = False  # 自己贴的，不因为搜索码整条拦
    raw = raw.strip()
    title, _, rest = raw.partition("\n")
    title, rest = title.strip(), rest.strip()
    if ENTRY_RE.search(add_scheme(title)):
        # 第一行里有链接 / 口令：标题不转链，整段都当正文
        rest = raw
        title = tidy(ENTRY_RE.sub(" ", add_scheme(title)))
    item = Item(source="manual", source_id=str(int(time.time() * 1000)), title=title,
                text=rest or title, cursor="", url="", images=[])
    rule = SimpleNamespace(name="手动", display_label="好价", allow_text_only=True,
                           ai_review=SimpleNamespace(enabled=True, profile="", prompt=TOOL_REVIEW_PROMPT))
    # 不用 Attribution / OwnLinksOnly：它们会把转不了的整条线报拦掉。这里转不了的链接保留原样，页面上标出「没转成」
    steps = (Normalize(), AIReview(), ConvertLinks(), Layout(), Render())
    async with httpx.AsyncClient(follow_redirects=True, timeout=20) as http:
        svc = SimpleNamespace(http=http)   # 这几个步骤只用到 http
        ctx = PostContext(item=item, settings=s, rule=rule)
        with trace() as events:
            for step in steps:
                result = await step.run(ctx, svc)
                if isinstance(result, Skip):
                    return {"ok": False, "error": result.reason, "events": [e[1] for e in events]}
    links = []
    for url, ll in ctx.links.items():
        conv = ll.conv
        links.append({
            "original": url,
            "url": conv.url or "",
            "image": conv.image or "",
            "commission": conv.commission,
            "token": conv.extra or "",
        })
    return {
        "ok": True,
        "qq": ctx.text,
        "wechat": ctx.wechat_text,
        "links": links,
        "images": ctx.images,
        "review": ctx.review_reason,   # AI 审核的理由（通过时的说明，或出错时的提示）
        "layout": "AI 排版" if ctx.ai_body else "程序排版",
        "events": [e[1] for e in events],
    }


class Handler(BaseHTTPRequestHandler):
    settings = None

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path != "/api/convert":
            return self._send(404, {"ok": False, "error": "not found"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            text = str(body.get("text") or "").strip()
            if not text:
                return self._send(400, {"ok": False, "error": "内容为空"})
            result = asyncio.run(convert(text, Handler.settings))
            self._send(200, result)
        except Exception as e:  # noqa: BLE001
            self._send(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})

    def log_message(self, fmt, *args):   # 不打印每个请求
        pass


def main():
    Handler.settings = load_settings()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"线报转链已启动：{url}（关掉这个窗口就停止）")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
