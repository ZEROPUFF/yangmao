"""单个链接转链的统一入口：按链接所属平台分派到 jd / taobao / pdd。
任何一步失败都返回空的 Conversion，调用方保留原链接。"""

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

    def api_view(self):
        """管理台「测试转链」用的旧格式：converted 为 False 表示口令模式不输出链接。"""
        return {"converted": False if self.drop_link else self.url, "image": self.image, "extra": self.extra}


async def convert_one(http, s, link):
    if not s.enable_convert or not s.ztk_appkey:
        return Conversion()
    link = re.split(r"[^\x00-\x7F]", link)[0].rstrip(".,;:!?)")
    conv = Conversion()
    try:
        if JD_HOST_RE.search(link) and s.jd_union_id:
            conv.url, conv.image, jkl = await convert_jd(http, s, link)
            if jkl:
                conv.extra = f"复制这条京口令打开京东：{jkl}"
        elif TB_HOST_RE.search(link):
            tpwd = None
            if s.ztk_sid_tb and s.tb_pid:
                conv.url, tpwd, conv.image = await convert_tb(http, s, link)
                if tpwd:
                    conv.extra = f"复制这条淘口令打开淘宝：{tpwd}"
                    if s.tb_link_mode != "link":
                        conv.drop_link = True
            if conv.image is None:
                conv.image = await tb_image(http, link)
            conv.is_item = bool(tpwd)
        elif PDD_HOST_RE.search(link) and pdd_ready(s):
            # 拼多多没有口令，只换短链
            conv.url, conv.image = await convert_pdd(http, s, link)
    except Exception as e:
        log(f"转链失败（保留原链接）{link}: {e}")
        return Conversion()
    conv.is_item = conv.is_item or bool(conv.image)
    if conv.url and not conv.drop_link:
        log(f"转链成功: {link} -> {conv.url}")
    return conv
