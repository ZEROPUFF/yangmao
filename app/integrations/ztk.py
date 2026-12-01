"""折淘客开放接口：主备两个地址，接口繁忙或网络出错时等一会儿重试。"""

import asyncio
import json
import re

ZTK_HOSTS = ["https://api.zhetaoke.com:10001", "http://api.zhetaoke.com:20000"]
UA = {"User-Agent": "xianbao-forwarder/3.0"}
MOBILE_UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15"}

RETRIES = 2                  # 主备两个地址都失败后，再整轮重试几次
RETRY_WAIT = (1.5, 4.0)      # 每次重试前等几秒（越往后等越久）
# 接口返回里出现这些字样，说明是一时繁忙 / 限流，过一会儿再试大概率能成；「商品解析错误」「签名错误」这类不重试
_BUSY_RE = re.compile(r"繁忙|频繁|稍后|太多|超时|限流|系统错误|服务器错误|busy|too many|rate limit|timeout|try again", re.I)


class ZtkBusy(Exception):
    """折淘客说忙，或者 HTTP 429 / 5xx。"""


class ConvertFail(Exception):
    """转链没成功，消息是给人看的原因（会写进日志，和线报、链接写在同一行）。"""


def brief(data, s, n=200):
    """日志里显示接口返回：截短，去掉密钥。"""
    text = str(data)[:n]
    for secret in (s.convert.zhetaoke.appkey, s.convert.pdd.app_secret):
        if secret:
            text = text.replace(secret, "***")
    return text


def _looks_busy(data):
    if not isinstance(data, dict):
        return False
    text = json.dumps(data, ensure_ascii=False)[:500]
    return bool(_BUSY_RE.search(text)) and not data.get("content")


async def _get_once(http, path, params):
    last = None
    for host in ZTK_HOSTS:
        try:
            resp = await http.get(f"{host}{path}", params=params, headers=UA, timeout=8)
            if resp.status_code == 429 or resp.status_code >= 500:
                raise ZtkBusy(f"HTTP {resp.status_code}")
            resp.raise_for_status()
            data = json.loads(resp.content.decode("utf-8", "replace"))
            if _looks_busy(data):
                raise ZtkBusy(str(data)[:120])
            return data
        except Exception as e:  # noqa: BLE001  换备用地址再试
            last = e
    raise last


async def ztk_get(http, path, params):
    """调折淘客接口。网络出错、HTTP 429/5xx、接口说「繁忙 / 请求太频繁」时重试，最多 1 + RETRIES 轮。
    正常返回（包括「解析失败」这类业务错误）直接交给调用方判断。"""
    last = None
    for attempt in range(1 + RETRIES):
        if attempt:
            await asyncio.sleep(RETRY_WAIT[min(attempt - 1, len(RETRY_WAIT) - 1)])
        try:
            return await _get_once(http, path, params)
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"折淘客接口不可达（重试 {RETRIES} 次后仍失败）: {type(last).__name__}: {last}")


async def fetch_mobile_page(http, url, limit=400_000):
    """用手机 UA 抓一个页面，返回前 limit 字节的文本；失败抛异常。"""
    resp = await http.get(url, headers=MOBILE_UA, timeout=8)
    resp.raise_for_status()
    return resp.content[:limit].decode("utf-8", "replace")
