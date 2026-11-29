"""配置：config.json 的结构定义（Pydantic）和带锁的读写。

- 加配置项：在 Settings 里加一个字段并给默认值，旧的 config.json 不用改。
- 规则(rules)和来源(sources)都是列表，每一项的结构见 Rule / SourceConfig。
- 程序运行中手动改了 config.json 也会生效（按文件修改时间自动重新读取）。
"""

import json
import os
import shutil
import threading

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .log import log
from .paths import CONFIG_PATH


class _Model(BaseModel):
    # extra="allow"：config.json 里认不出的字段原样保留，不会因为保存而丢失
    model_config = ConfigDict(extra="allow", coerce_numbers_to_str=True)


class RuleMatch(_Model):
    any_keywords: list[str] = Field(default_factory=list)   # 命中任意一个即可
    none_keywords: list[str] = Field(default_factory=list)  # 出现任意一个就不命中
    sources: list[str] = Field(default_factory=list)        # 只对这些来源 id 生效；空 = 所有来源


class Rule(_Model):
    name: str
    enabled: bool = True
    label: str = ""  # 消息开头【】里的文字，留空用 name
    match: RuleMatch = Field(default_factory=RuleMatch)

    @property
    def display_label(self):
        return self.label or self.name


class SourceConfig(_Model):
    id: str                       # 唯一标识，进度按它记录，定了就别改
    type: str                     # 对应 app/sources/__init__.py 里注册的来源类型
    name: str = ""
    enabled: bool = True
    interval: int | None = None   # 轮询间隔秒数；留空用 xianbao_poll_seconds


DEFAULT_RULES = [
    {"name": "号卡情报", "match": {"any_keywords": ["话费", "流量", "套餐", "中国移动", "中国电信", "中国联通", "广电"]}},
    {"name": "福利线报", "match": {"any_keywords": ["免费", "VPS", "域名", "红包", "AI额度"]}},
]

DEFAULT_SOURCES = [
    {"id": "xianbao_fun", "type": "xianbao_fun", "name": "线报酷"},
]


class Settings(_Model):
    # QQ 机器人
    app_id: str = ""
    app_secret: str = ""
    group_openid: str = ""
    # 管理台 / 推送口
    push_host: str = "127.0.0.1"
    push_port: int = 18080
    push_key: str = ""
    # 来源与规则
    xianbao_poll_seconds: int = 60
    sources: list[SourceConfig] = Field(default_factory=lambda: [SourceConfig(**s) for s in DEFAULT_SOURCES])
    rules: list[Rule] = Field(default_factory=lambda: [Rule(**r) for r in DEFAULT_RULES])
    # 处理开关
    enable_convert: bool = True
    enable_image: bool = True
    enable_roundup: bool = True
    roundup_min_links: int = 3
    max_links_per_post: int = 3
    min_prose_chars: int = 12
    tb_link_mode: str = "tpwd"
    max_images_per_post: int = 3
    skip_no_action: bool = True
    # AI 排版
    enable_ai_layout: bool = False
    ai_base_url: str = "https://api.tokenrouter.com/v1"
    ai_model: str = "deepseek/deepseek-v4.1-flash-1017-free"
    ai_api_key: str = ""
    # 转链账号
    ztk_appkey: str = ""
    ztk_sid_tb: str = ""
    tb_pid: str = ""
    jd_union_id: str = ""


class ConfigError(Exception):
    pass


def _migrate(raw):
    """把 v2 的配置格式升级到当前格式。返回 (新 dict, 是否有改动)。"""
    changed = False
    if "rules" not in raw:
        groups = raw.get("xianbao_groups") or [
            {"name": r["name"], "keywords": r["match"]["any_keywords"]} for r in DEFAULT_RULES
        ]
        raw["rules"] = [
            {"name": g.get("name", ""), "match": {"any_keywords": list(g.get("keywords") or [])}}
            for g in groups
            if g.get("name")
        ]
        changed = True
    if "xianbao_groups" in raw:
        raw.pop("xianbao_groups")
        changed = True
    return raw, changed


class ConfigStore:
    def __init__(self, path=CONFIG_PATH):
        self._path = path
        self._lock = threading.RLock()
        self._mtime = None
        self._settings = self._load(strict=True)

    # ---- 对外接口 ----

    def get(self) -> Settings:
        """返回当前配置。文件被手动改过时自动重新读取；读失败就继续用上一份。"""
        with self._lock:
            mtime = self._file_mtime()
            if mtime != self._mtime:
                fresh = self._load(strict=False)
                if fresh is not None:
                    self._settings = fresh
                    log("检测到 config.json 有改动，已重新加载")
            return self._settings

    def update(self, fn) -> Settings:
        """读-改-写一次完成，期间加锁。fn 接收一个 dict 并原地修改。
        校验不通过会抛 ValidationError，文件不会被改动。"""
        with self._lock:
            data = self.get().model_dump()
            fn(data)
            new = Settings.model_validate(data)
            self._write(new)
            self._settings = new
            return new

    # ---- 内部 ----

    def _file_mtime(self):
        try:
            return os.path.getmtime(self._path)
        except OSError:
            return None

    def _load(self, strict):
        self._mtime = self._file_mtime()
        try:
            with open(self._path, encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError) as e:
            return self._fail(f"config.json 读取失败（不是合法 JSON？）: {e}", strict)
        if not isinstance(raw, dict):
            return self._fail("config.json 最外层必须是 {...} 对象", strict)
        raw, changed = _migrate(raw)
        try:
            settings = Settings.model_validate(raw)
        except ValidationError as e:
            return self._fail(f"config.json 内容不合法: {e}", strict)
        if changed and os.path.exists(self._path):
            shutil.copyfile(self._path, self._path + ".bak")
            self._write(settings)
            log("config.json 已升级到新格式（关键词分组 → rules），原文件备份为 config.json.bak")
        return settings

    def _fail(self, msg, strict):
        if strict:
            raise ConfigError(msg)
        log(msg + "；继续使用上一次的配置")
        return None

    def _write(self, settings):
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings.model_dump(), f, ensure_ascii=False, indent=2)
        os.replace(tmp, self._path)
        self._mtime = self._file_mtime()
