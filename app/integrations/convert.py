"""单个链接转链的统一入口：按链接所属平台分派到 jd / taobao / pdd。
每个平台在 config.json 的 convert 下有自己的开关和账号；平台关掉、账号没填或转链失败，都返回空的 Conversion，调用方保留原链接。"""

import re
from dataclasses import dataclass

from ..log import log
from .jd import convert_jd
from .pdd import PDD_HOST_RE, convert_pdd, pdd_ready
from .taobao import convert_tb, tb_image

JD_HOST_RE = re.compile(r"(u\.jd\.com|item\.jd\.com|3\.cn|jd\.com)", re.I)
TB_HOST_RE = re.compile(r"(taobao\.com|tmall\.com|tb\.cn)", re.I)


@dataclass
class Conversion:
    url: str | None = None     # 推广链接；None = 没转成，用原链接
    drop_link: bool = False    # True = 消息里不放链接（淘宝口令模式只留口令）
    image: str | None = None   # 商品主图
    extra: str | None = None   # 附加一行，例如口令
    is_item: bool = False      # 确认是单品（有商品图或淘口令），用于合集判定
    page: dict | None = None   # 淘宝：领券落地页要用的商品和券信息（见 taobao._page_data）
    comm: dict | None = None   # 京东 / 拼多多的佣金 {"rate": 比例 %, "fee": 每单元}；淘宝的在 page 里
    landing: bool = False      # url 是淘宝领券落地页短链接（微信版也发它，不换成口令）

    @property
    def commission(self):
        """佣金说明，例如「3.01%，约 0.18 元/单」；没有返回空字符串。只在管理台显示，不发到群里。"""
        p = self.page or {}
        c = self.comm or {}
        rate = p.get("commission_rate") or c.get("rate")
        fee = p.get("commission_fee") or c.get("fee")
        if not rate and not fee:
            return ""
        return "，".join(x for x in (f"{rate}%" if rate else "", f"约 {fee} 元/单" if fee else "") if x)

    def api_view(self):
        """管理台「测试转链」用的旧格式：converted 为 False 表示口令模式不输出链接。"""
        return {"converted": False if self.drop_link else self.url, "image": self.image, "extra": self.extra,
                "commission": self.commission}


def platform_of(link):
    """链接属于哪个平台：jd / taobao / pdd / None。"""
    if JD_HOST_RE.search(link):
        return "jd"
    if TB_HOST_RE.search(link):
        return "taobao"
    if PDD_HOST_RE.search(link):
        return "pdd"
    return None


PLATFORM_NAMES = {"jd": "京东", "taobao": "淘宝", "pdd": "拼多多"}


async def convert_one(http, s, link, ref=""):
    """ref 是日志里标明「哪条线报」的前缀，例如 线报 xianbao_fun#123「标题」；成功和失败都只写一行日志。"""
    c = s.convert
    if not c.enabled or not c.zhetaoke.appkey:
        return Conversion()
    link = re.split(r"[^\x00-\x7F]", link)[0].rstrip(".,;:!?)")
    platform = platform_of(link)
    name = PLATFORM_NAMES.get(platform, "")
    head = (ref + " " if ref else "") + name
    conv = Conversion()
    try:
        if platform == "jd" and c.jd.enabled and c.jd.union_id:
            conv.url, conv.image, jkl, conv.comm = await convert_jd(http, s, link)
            if jkl and c.jd.with_jkl:
                conv.extra = f"复制这条京口令打开京东：{jkl}"
        elif platform == "taobao" and c.taobao.enabled:
            tpwd = None
            if c.taobao.sid and c.taobao.pid:
                try:
                    conv.url, tpwd, conv.image, conv.page = await convert_tb(http, s, link)
                except Exception as e:  # noqa: BLE001  没转成也去拿商品图
                    log(f"{head}转链失败（保留原链接）{link}: {e}")
                if tpwd:
                    conv.extra = f"复制这条淘口令打开淘宝：{tpwd}"
                    if c.taobao.link_mode != "link":
                        conv.drop_link = True
            if conv.image is None:
                conv.image = await tb_image(http, link)
            conv.is_item = bool(tpwd)
        elif platform == "pdd" and c.pdd.enabled and pdd_ready(s):
            # 拼多多没有口令，只换短链
            conv.url, conv.image, conv.comm = await convert_pdd(http, s, link)
    except Exception as e:
        log(f"{head}转链失败（保留原链接）{link}: {e}")
        return Conversion()
    conv.is_item = conv.is_item or bool(conv.image)
    if conv.url:
        log(f"{head}转链成功: {link} -> " + ("淘口令（口令模式不放链接）" if conv.drop_link else conv.url)
            + (f"，佣金 {conv.commission}" if conv.commission else ""))
    return conv
