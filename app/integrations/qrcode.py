"""图片里有没有二维码（OpenCV 的 QRCodeDetector）。

没装 opencv-python-headless 时 available() 返回 False，调用方只按文字判断。
图片下载最多 MAX_BYTES，太大的、下载失败的当成没有二维码（不因为图打不开就拦掉整条）。
"""

import asyncio

MAX_BYTES = 3 * 1024 * 1024
MAX_IMAGES = 4

try:
    import cv2
    import numpy as np
except Exception:  # noqa: BLE001  没装就只看文字
    cv2 = None
    np = None


def available():
    return cv2 is not None


def _has_qr(data):
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return False
    h, w = img.shape[:2]
    scale = 1600 / max(h, w)
    if scale < 1:   # 长图、大图先缩小，识别快一些
        img = cv2.resize(img, (int(w * scale), int(h * scale)))
    det = cv2.QRCodeDetector()
    ok, points = det.detect(img)
    if ok and points is not None:
        return True
    try:   # 一张图里好几个码（银行活动常见）
        ok, _, points, _ = det.detectAndDecodeMulti(img)
        return bool(ok and points is not None and len(points))
    except Exception:  # noqa: BLE001
        return False


async def image_has_qr(http, url):
    try:
        resp = await http.get(url, timeout=8)
        if resp.status_code != 200 or len(resp.content) > MAX_BYTES:
            return False
        return await asyncio.to_thread(_has_qr, resp.content)
    except Exception:  # noqa: BLE001
        return False


async def any_has_qr(http, urls):
    """前 MAX_IMAGES 张图里有一张有二维码就返回那张的地址，否则 None。"""
    if not available():
        return None
    urls = [u for u in (urls or []) if u][:MAX_IMAGES]
    results = await asyncio.gather(*(image_has_qr(http, u) for u in urls))
    return next((u for u, hit in zip(urls, results) if hit), None)
