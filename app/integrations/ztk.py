"""折淘客开放接口：主备两个地址，依次尝试。"""

import json

ZTK_HOSTS = ["https://api.zhetaoke.com:10001", "http://api.zhetaoke.com:20000"]
UA = {"User-Agent": "xianbao-forwarder/3.0"}
MOBILE_UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15"}


async def ztk_get(http, path, params):
    last = None
    for host in ZTK_HOSTS:
        try:
            resp = await http.get(f"{host}{path}", params=params, headers=UA, timeout=8)
            resp.raise_for_status()
            return json.loads(resp.content.decode("utf-8", "replace"))
        except Exception as e:
            last = e
    raise RuntimeError(f"折淘客接口不可达: {last}")


async def fetch_mobile_page(http, url, limit=400_000):
    """用手机 UA 抓一个页面，返回前 limit 字节的文本；失败抛异常。"""
    resp = await http.get(url, headers=MOBILE_UA, timeout=8)
    resp.raise_for_status()
    return resp.content[:limit].decode("utf-8", "replace")
