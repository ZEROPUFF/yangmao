"""来源注册表：config.json 里 sources[].type 对应这里的类。"""

from ..log import log
from .base import FetchResult, Item, PollSource
from .xianbao_fun import XianbaoFunSource

SOURCE_TYPES = {
    XianbaoFunSource.type: XianbaoFunSource,
}


def build_poll_sources(settings):
    sources = []
    seen_ids = set()
    for cfg in settings.sources.items:
        cls = SOURCE_TYPES.get(cfg.type)
        if cls is None:
            log(f"来源「{cfg.name or cfg.id}」的类型 {cfg.type} 未注册，已忽略")
            continue
        if cfg.id in seen_ids:
            log(f"来源 id {cfg.id} 重复，后一个已忽略")
            continue
        seen_ids.add(cfg.id)
        sources.append(cls(cfg))
    return sources


__all__ = ["FetchResult", "Item", "PollSource", "SOURCE_TYPES", "build_poll_sources"]
