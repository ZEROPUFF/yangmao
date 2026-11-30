"""找图：从线报酷的帖子里挑「减很多的下单页截图」，按日期存到 materials/日期/，拿去做宣传素材。

管理台「找图」页调用：点「开始找图」后在后台跑，页面轮询进度。和转发流程互不影响，不会往群里发东西。
- 线报酷列表接口不带图片，要打开原帖页面取图（和发群配图一样）；
- 每张图交给看图模型（默认 config.json 里名为 zhipu 的接口，用智谱免费的 glm-4.6v-flash / glm-4v-flash），
  判断是不是下单页、到手价、原价、商品、是不是日用品、有没有别人的个人信息；
- 扫过的帖子记在 materials/scanned.json，下次跳过。
"""

import asyncio
import base64
import json
import os
import re
import sqlite3
import time
from datetime import datetime

from .log import log
from .paths import DB_PATH, ROOT
from .sources.xianbao_fun import API_URL, UA, extract_post_images

OUT_DIR = os.path.join(ROOT, "materials")
SCANNED_PATH = os.path.join(OUT_DIR, "scanned.json")
PAGE_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
VISION_MODELS = ["glm-4.6v-flash", "glm-4v-flash"]   # 智谱免费看图模型，前一个忙就用后一个
MAX_IMAGES_PER_POST = 3
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

PROMPT = (
    "判断这张图是不是电商的下单页 / 购物车 / 结算页 / 订单确认页截图（能看到商品、数量和最终要付的价格），"
    "商品详情页、宣传海报、聊天截图都不算。只输出一行 JSON，不要别的文字：\n"
    '{"order_page": true或false, "final_price": 到手价数字或null, "original_price": 原价数字或null, '
    '"product": "商品名，十个字以内", "daily_use": 是否日用品（纸巾、洗护、牙膏、清洁、厨房、收纳、零食饮料这类日常消耗品）true或false, '
    '"personal_info": 图里有没有能看清的别人昵称、头像、收货地址、手机号 true或false}'
)


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------- 素材库（磁盘上的 materials/日期/） ----------------

def _index_path(day):
    return os.path.join(OUT_DIR, day, "index.json")


def _read_index(day):
    try:
        return json.load(open(_index_path(day), encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _write_index(day, items):
    os.makedirs(os.path.join(OUT_DIR, day), exist_ok=True)
    json.dump(sorted(items, key=lambda x: -x.get("off", 0)), open(_index_path(day), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)


def list_days():
    """[{day, count}]，新的日期在前。"""
    if not os.path.isdir(OUT_DIR):
        return []
    days = [d for d in os.listdir(OUT_DIR) if DAY_RE.match(d) and os.path.isdir(os.path.join(OUT_DIR, d))]
    return [{"day": d, "count": len(_read_index(d))} for d in sorted(days, reverse=True)]


def list_items(day):
    if not DAY_RE.match(day or ""):
        return []
    return [x for x in _read_index(day) if os.path.exists(os.path.join(OUT_DIR, day, x["file"]))]


def image_path(day, file):
    """素材图片的磁盘路径；日期或文件名不合法、不在素材库里时返回 None（防止读到别的文件）。"""
    if not DAY_RE.match(day or "") or not file or "/" in file or "\\" in file or file.startswith("."):
        return None
    if file not in {x["file"] for x in _read_index(day)}:
        return None
    path = os.path.join(OUT_DIR, day, file)
    return path if os.path.isfile(path) else None


def delete_item(day, file):
    path = image_path(day, file)
    if not path:
        return False
    os.remove(path)
    _write_index(day, [x for x in _read_index(day) if x["file"] != file])
    return True


def _load_scanned():
    try:
        return set(json.load(open(SCANNED_PATH, encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def _save_scanned(ids):
    os.makedirs(OUT_DIR, exist_ok=True)
    keep = sorted(ids, key=lambda x: int(x) if str(x).isdigit() else 0)[-20000:]   # 只留最近的，文件别越来越大
    json.dump(keep, open(SCANNED_PATH, "w", encoding="utf-8"))


# ---------------- 找图任务 ----------------

class ShotFinder:
    """同一时间只跑一个找图任务；status() 给页面看进度。"""

    def __init__(self):
        self._task = None
        self.state = {"running": False}

    def status(self):
        return dict(self.state)

    def start(self, http, settings, pages=3, min_off=0.5, daily_only=True, sent_only=False, rescan=False):
        if self._task and not self._task.done():
            return False
        self.state = {
            "running": True, "started_at": time.time(), "finished_at": None, "error": "",
            "params": {"pages": pages, "min_off": min_off, "daily_only": daily_only, "sent_only": sent_only},
            "total": 0, "done": 0, "with_img": 0, "images": 0, "order": 0, "kept": 0, "img_fail": 0, "ai_fail": 0,
            "found": [],
        }
        self._task = asyncio.create_task(self._run(http, settings, pages, min_off, daily_only, sent_only, rescan))
        return True

    def stop(self):
        if self._task and not self._task.done():
            self._task.cancel()
            return True
        return False

    async def _run(self, http, settings, pages, min_off, daily_only, sent_only, rescan):
        st = self.state
        try:
            profile = settings.ai.profiles.get("zhipu")
            if not profile or not profile.api_key:
                raise RuntimeError("AI 接口里没有名为 zhipu 的智谱接口（或没填 Key），找图要用它看图")
            scanned = set() if rescan else _load_scanned()
            posts = [p for p in await self._list_posts(http, pages, sent_only) if p[0] not in scanned]
            st["total"] = len(posts)
            sem = asyncio.Semaphore(4)

            async def one(post):
                async with sem:
                    try:
                        if await self._scan_post(http, profile, post, min_off, daily_only):
                            scanned.add(post[0])
                    finally:
                        st["done"] += 1

            try:
                await asyncio.gather(*(one(p) for p in posts))
            finally:
                _save_scanned(scanned)
        except asyncio.CancelledError:
            st["error"] = "已手动停止"
        except Exception as e:  # noqa: BLE001
            st["error"] = f"{type(e).__name__}: {e}"[:200]
            log(f"找图出错: {st['error']}")
        finally:
            st["running"] = False
            st["finished_at"] = time.time()
            if st.get("kept") or st.get("total"):
                log(f"找图结束：扫了 {st['done']} 条帖子，看了 {st['images']} 张图，选中 {st['kept']} 张")

    async def _list_posts(self, http, pages, sent_only):
        """要扫的帖子：[(帖子 id, 标题, 原帖地址, 日期)]，新的在前。"""
        if sent_only:
            db = sqlite3.connect(DB_PATH)
            try:
                rows = db.execute("SELECT source_id, title, sent_at FROM sent WHERE source = 'xianbao_fun' "
                                  "ORDER BY sent_at DESC").fetchall()
            finally:
                db.close()
            first = (await http.get(API_URL, headers=UA, timeout=20)).json()["data"]["items"][0]
            pattern = str(first["url"]).replace(str(first["id"]), "{id}")
            return [(sid, t, pattern.format(id=sid), datetime.fromtimestamp(ts).strftime("%Y-%m-%d")) for sid, t, ts in rows]
        posts = []
        for page in range(1, max(1, pages) + 1):
            d = (await http.get(API_URL + f"&page={page}", headers=UA, timeout=20)).json()["data"]
            for it in d.get("items") or []:
                day = datetime.fromtimestamp(it.get("published_at") or time.time()).strftime("%Y-%m-%d")
                posts.append((str(it["id"]), (it.get("title") or "").strip(), it.get("url"), day))
            if not d.get("has_more"):
                break
        return posts

    async def _scan_post(self, http, profile, post, min_off, daily_only):
        """扫一条帖子。返回 True 表示扫完了（下次跳过）；原帖打不开返回 False，下次再试。"""
        st = self.state
        sid, title, url, day = post
        try:
            page = await http.get(url, headers=PAGE_UA, timeout=15)
            imgs = extract_post_images(page.text, str(page.url)) if page.status_code == 200 else []
        except Exception:  # noqa: BLE001
            return False
        if not imgs:
            return True
        st["with_img"] += 1
        for idx, img_url in enumerate(imgs[:MAX_IMAGES_PER_POST], 1):
            try:
                r = await http.get(img_url, headers={**PAGE_UA, "Referer": url}, timeout=15)
                r.raise_for_status()
            except Exception:  # noqa: BLE001
                st["img_fail"] += 1   # QQ 群图过期、图床拒绝这类，没办法
                continue
            mime = r.headers.get("content-type", "image/jpeg").split(";")[0]
            if not mime.startswith("image/") or len(r.content) < 5000:
                continue   # 太小的多半是表情、图标
            st["images"] += 1
            v = await self._ask(http, profile, r.content, mime)
            if v is None:
                st["ai_fail"] += 1
                continue
            if not v.get("order_page"):
                continue
            st["order"] += 1
            fp, op = _num(v.get("final_price")), _num(v.get("original_price"))
            off = 1 - fp / op if fp and op and op > fp else None
            if not off or off < min_off or (daily_only and not v.get("daily_use")):
                continue
            ext = {"image/png": ".png", "image/webp": ".webp"}.get(mime, ".jpg")
            name = re.sub(r'[\\/:*?"<>|\s]+', "", str(v.get("product") or title))[:20]
            fname = f"减{round(off * 100)}%_{fp:g}元_{name}_{sid}_{idx}{ext}"
            os.makedirs(os.path.join(OUT_DIR, day), exist_ok=True)
            with open(os.path.join(OUT_DIR, day, fname), "wb") as f:
                f.write(r.content)
            entry = {"file": fname, "day": day, "title": title, "post": url, "product": v.get("product"),
                     "final_price": fp, "original_price": op, "off": round(off, 3),
                     "personal_info": bool(v.get("personal_info")), "found_at": time.time()}
            _write_index(day, [x for x in _read_index(day) if x["file"] != fname] + [entry])
            st["kept"] += 1
            st["found"] = ([entry] + st["found"])[:20]
        return True

    async def _ask(self, http, profile, img, mime):
        data_url = f"data:{mime};base64," + base64.b64encode(img).decode()
        for model in VISION_MODELS:
            body = {"model": model, "temperature": 0.1, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": data_url}}, {"type": "text", "text": PROMPT}]}]}
            if model == "glm-4.6v-flash":
                body["thinking"] = {"type": "disabled"}   # 不要思考过程，快很多
            try:
                r = await http.post(profile.base_url.rstrip("/") + "/chat/completions",
                                    headers={"Authorization": "Bearer " + profile.api_key}, json=body, timeout=60)
                if r.status_code != 200:
                    continue
                text = r.json()["choices"][0]["message"].get("content") or ""
                m = re.search(r"\{.*\}", text, re.S)
                if m:
                    return json.loads(m.group(0))
            except Exception:  # noqa: BLE001
                continue
        return None
