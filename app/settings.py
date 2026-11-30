"""配置：config.json 的结构定义（Pydantic）和带锁的读写。

- 加配置项：在 Settings 里加一个字段并给默认值，旧的 config.json 不用改。
- 规则(rules)和来源(sources)都是列表，每一项的结构见 Rule / SourceConfig。
- AI 接口写在 ai_profiles 里（名字随意），ai_review / ai_layout 按名字引用。
- 程序运行中手动改了 config.json 也会生效（按文件修改时间自动重新读取）。
"""

import json
import os
import re
import shutil
import threading
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .log import log
from .paths import CONFIG_PATH


class _Model(BaseModel):
    # extra="allow"：config.json 里认不出的字段原样保留，不会因为保存而丢失
    model_config = ConfigDict(extra="allow", coerce_numbers_to_str=True)


class RuleMatch(_Model):
    scope: Literal["title", "all"] = "all"                  # 关键词在哪里找：title=只看标题，all=标题+正文
    any_keywords: list[str] = Field(default_factory=list)   # 命中任意一个即可；留空 = 不按关键词筛
    none_keywords: list[str] = Field(default_factory=list)  # 出现任意一个就不命中（范围同 scope）
    sources: list[str] = Field(default_factory=list)        # 只对这些来源 id 生效；空 = 所有来源
    categories: list[str] = Field(default_factory=list)          # 只要这些分类；空 = 不限
    exclude_categories: list[str] = Field(default_factory=list)  # 排除这些分类
    max_price: float | None = None  # 标题里的价格不超过这个数才命中；标题没写价格的不命中


class RuleAIReview(_Model):
    enabled: bool = False      # 这条规则命中的线报要不要过 AI 审核（还需全局 ai_review.enabled 打开）
    profile: str = ""          # 用哪套 AI 接口；留空用全局 ai_review.profile
    prompt: str = ""           # 审核标准；留空用全局 ai_review.prompt


class Rule(_Model):
    name: str
    enabled: bool = True
    label: str = ""  # 消息开头【】里的文字，留空用 name
    match: RuleMatch = Field(default_factory=RuleMatch)
    allow_text_only: bool | None = None  # 没链接/口令的纯文字帖发不发；留空跟随全局 skip_no_action
    ai_review: RuleAIReview = Field(default_factory=RuleAIReview)

    @property
    def display_label(self):
        return self.label or self.name


class AIProfile(_Model):
    """一套 OpenAI 兼容接口。审核、排版各自引用一套，可以相同也可以不同。"""
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    timeout: float = 25
    temperature: float = 0.3

    @property
    def usable(self):
        return bool(self.base_url.strip() and self.model.strip() and self.api_key.strip())


DEFAULT_REVIEW_PROMPT = (
    "你是QQ线报群的审核员，判断这条线报值不值得转发到群里。"
    "值得转发：普通人看了自己一个人就能直接去参与或购买的优惠、活动、福利。"
    "不转发：提问求助、吐槽闲聊、晒单、经验讨论、广告引流、明显已结束的活动、看不懂在说什么的内容；"
    "以及帮别人引流的——帖子里贴着发帖人或别人的个人邀请码、邀请链接、助力链接、组队码，"
    "或者让大家交换邀请码、互相助力、砍一刀、互点的互助帖。"
    "只是介绍「邀请好友各得一份」这类活动玩法、没贴任何人的邀请码或链接的，可以通过。"
)

# v3.1 之前的排版提示词（不支持占位符），配置里还是这段的会自动换成新的
LEGACY_LAYOUT_PROMPT = (
    "你是QQ群线报排版助手。把给定的线报正文整理成干净易读的群消息正文："
    "保留所有价格、优惠力度、规格、领取步骤等关键信息，数字和金额一字不改；"
    "删掉重复出现的标题、口水话、乱码和无意义符号；"
    "不要添加原文没有的信息，不要输出链接、不要输出口令、不要用Markdown；"
    "控制在150字以内，可自然分行。"
)

DEFAULT_LAYOUT_PROMPT = (
    "你是QQ群线报排版助手。把线报原文整理成清楚易读的群消息正文。"
    "原文里的链接和口令已经换成〔链接1〕〔口令1〕这样的占位符。要求：\n"
    "1. 保留价格、优惠力度、规格、领券和下单步骤，数字和金额一字不改，不要自己计算或换算；\n"
    "2. 每个〔链接N〕单独占一行，放在它对应的说明下面，例如「领券：」下一行放领券链接，「下单：」下一行放下单链接；"
    "〔口令N〕原样放在句子里；\n"
    "3. 原文有好几个商品时，按商品分段，每段先写商品名和价格，再放它的链接，不要把后面的商品当成凑单；"
    "只有原文写了「凑单」的才是凑单；\n"
    "4. 和这次优惠无关的占位符（例如店铺首页）可以去掉，其余的原样保留；不能编造原文没有的占位符；\n"
    "5. 删掉和标题重复的话、口水话、表情和乱码，不要添加原文没有的信息；\n"
    "6. 不要写标题，不要输出网址，不要用Markdown，文字部分控制在200字以内。"
)


class AIReviewConfig(_Model):
    enabled: bool = False                      # 总开关；关掉后所有规则都不审核
    profile: str = "review"                    # 默认用哪套 AI 接口
    on_error: Literal["pass", "skip"] = "pass"  # AI 出错/超时/格式不对时：pass=放行，skip=不发
    prompt: str = DEFAULT_REVIEW_PROMPT        # 默认审核标准，规则可以单独覆盖
    max_chars: int = 1500                      # 送给 AI 的正文最多多少字
    retries: int = 1                           # 出错后重试几次，都失败才按 on_error 处理


class AILayoutConfig(_Model):
    profile: str = "layout"
    # 兜底接口：主接口出错、超时或结果不合格时，用这套再排一次；留空不兜底
    fallback_profile: str = ""
    prompt: str = DEFAULT_LAYOUT_PROMPT


# 原帖里见过的变体写法 → 本字（收进来时还原，规则和价格识别才认得）
# 「卷」「圆」不在这里：原帖里绝大多数是卷纸、汤圆、圆领这类正常用法
DEFAULT_NORMALIZE_MAP = {
    "亓": "元", "忦": "价", "劵": "券", "倦": "券", "荳": "豆", "箪": "单", "単": "单",
    "兔箪": "免单", "兔单": "免单", "红苞": "红包", "红'苞": "红包", "苞邮": "包邮", "苞.邮": "包邮",
    "`": "",
}

# 本字 → 变体写法（发出去前替换）。链接和口令不会被替换。
DEFAULT_OBFUSCATE_MAP = {
    "元": "亓", "价": "忦", "券": "劵", "京豆": "京荳",
    "红包": "红苞", "包邮": "苞邮", "免单": "兔箪", "下单": "下箪",
}


class DedupeConfig(_Model):
    """标题相似的线报在一段时间内只发一次（同一活动常被好几个人重复发）。"""
    enabled: bool = True
    window_hours: float = 12      # 和多久以内发过的比
    similarity: float = 0.85      # 两个标题对上的字数占较短那个的比例，达到多少算重复（0~1，越大越严格）
    min_chars: int = 4            # 较短的标题不到这么多字时，只有完全相同才算重复


# 原帖正文里线报酷 / 原论坛自动加的套话（正则），收进来时删掉。链接本身不在这些片段里，不受影响
DEFAULT_NOISE_PATTERNS = [
    # 赚客吧版规
    r"1\.\s*特别提醒[，,].{0,60}?赚品交换区[;；]?\s*(?:2\.\s*严禁发布.{0,40}?帖子[;；]?\s*)?(?:3\.\s*严禁发布.{0,40}?帖子[;；]?)?",
    # 线报酷识别图片里的二维码 / 条码后加的提示；后面跟的纯数字是商品条码，没用
    r"智能AI助手为您解析出二维码链接[:：]?\s*(?:\d{8,14}(?!\d))?",
    r"智能AI助手提醒您[:：]?\s*已帮您把京东ID转成链接[:：]?",
    # 微博转发时带的关联时间
    r"关联内容\(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\)",
]


class NoiseFilterConfig(_Model):
    enabled: bool = True
    patterns: list[str] = Field(default_factory=lambda: list(DEFAULT_NOISE_PATTERNS))

    @field_validator("patterns")
    @classmethod
    def _check_patterns(cls, v):
        out = []
        for i, p in enumerate(v):
            p = str(p).strip()
            if not p:
                continue
            try:
                re.compile(p)
            except re.error as e:
                raise ValueError(f"第 {i + 1} 条不是合法的正则表达式：{e}") from e
            out.append(p)
        return out


# 别人的邀请 / 推广链接：链接参数名（不区分大小写），出现任意一个且有值就算
DEFAULT_AFF_PARAMS = [
    "inviteCode", "invite_code", "inviter", "inviterId", "inviter_id", "inviteUid", "invite_uid",
    "invitationCode", "invitation_code", "aff", "affid", "aff_id", "aff_code",
    "referralCode", "referral_code", "referrer", "ref_code", "refcode", "refer_code",
    "shareUid", "share_uid", "sharerId", "sharer_id", "fromUid", "from_uid",
    "recommendCode", "recommend_code", "tjcode", "promoterId", "promoter_id", "eleUid", "fissionCode",
]
# 链接里出现就算（正则，匹配整个链接）
DEFAULT_AFF_URL_PATTERNS = [
    r"/invited?(?:[/?#]|$)",   # 邀请落地页，例如 …/pro-trial/invited?inviteCode=…
    r"[-/]fission[-/]",         # 「裂变」拉新页面
]
# 正文里出现就算（正则）：明确是在推自己的邀请码 / 链接
DEFAULT_AFF_TEXT_PATTERNS = [
    r"(?:填|输入|填写|用|我的)\s*(?:邀请码|推荐码|邀请口令)\s*[:：]?\s*[A-Za-z0-9]{4,}",
    r"(?:用|点|打开|走)\s*我的\s*(?:邀请|推荐|专属)?\s*链接",
    r"扫\s*我的\s*(?:码|二维码|组队码)",
    r"我的组队码",
]


class AffFilterConfig(_Model):
    """原帖里带着别人的邀请码 / 推广链接时，整条不发。京东淘宝链接会换成自己的推广链接，不在此列。"""
    enabled: bool = True
    url_params: list[str] = Field(default_factory=lambda: list(DEFAULT_AFF_PARAMS))
    url_patterns: list[str] = Field(default_factory=lambda: list(DEFAULT_AFF_URL_PATTERNS))
    text_patterns: list[str] = Field(default_factory=lambda: list(DEFAULT_AFF_TEXT_PATTERNS))

    @field_validator("url_patterns", "text_patterns")
    @classmethod
    def _check_regex(cls, v):
        out = []
        for i, p in enumerate(v):
            p = str(p).strip()
            if not p:
                continue
            try:
                re.compile(p)
            except re.error as e:
                raise ValueError(f"第 {i + 1} 条不是合法的正则表达式：{e}") from e
            out.append(p)
        return out

    @field_validator("url_params")
    @classmethod
    def _clean_params(cls, v):
        return [str(x).strip() for x in v if str(x).strip()]


class TextReplaceConfig(_Model):
    normalize: bool = True
    normalize_map: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_NORMALIZE_MAP))
    obfuscate: bool = True
    obfuscate_map: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_OBFUSCATE_MAP))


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

DEFAULT_LAYOUT_PROFILE = {
    "base_url": "https://api.tokenrouter.com/v1",
    "model": "deepseek/deepseek-v4.1-flash-1017-free",
    "api_key": "",
}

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
    max_links_per_post: int = 5   # 每条线报最多转链、发送几个链接（按原文顺序，店铺链接不算）
    min_prose_chars: int = 12
    tb_link_mode: str = "tpwd"
    max_images_per_post: int = 3
    post_images: bool = True   # 配原帖里的图（原帖有图就用原帖的，没有再用转链拿到的商品图）
    # 发送格式：markdown = 文字、可点链接和所有图片合成一条消息；classic = 第一张图配文字，其余图各发一条
    send_format: Literal["markdown", "classic"] = "markdown"
    md_image_width: int = 150        # Markdown 里每张图的显示宽度（px），高度按原图比例
    md_image_max_height: int = 200   # 显示高度上限（px），长图会按这个再缩小
    skip_no_action: bool = True
    # AI：接口配置（可以有多套），以及审核、排版各自用哪套
    ai_profiles: dict[str, AIProfile] = Field(default_factory=lambda: {"layout": AIProfile(**DEFAULT_LAYOUT_PROFILE)})
    ai_review: AIReviewConfig = Field(default_factory=AIReviewConfig)
    enable_ai_layout: bool = False
    ai_layout: AILayoutConfig = Field(default_factory=AILayoutConfig)
    # 正文清理（删掉版规、自动提示这类套话）
    noise_filter: NoiseFilterConfig = Field(default_factory=NoiseFilterConfig)
    # 别人的邀请 / aff 链接：带了就整条不发
    aff_filter: AffFilterConfig = Field(default_factory=AffFilterConfig)
    # 文字替换（变体还原 / 发出前替换）
    text_replace: TextReplaceConfig = Field(default_factory=TextReplaceConfig)
    # 去重
    dedupe: DedupeConfig = Field(default_factory=DedupeConfig)
    # 转链账号
    ztk_appkey: str = ""
    ztk_sid_tb: str = ""
    tb_pid: str = ""
    jd_union_id: str = ""
    # 拼多多：自己在拼多多开放平台建的应用 + 多多进宝推广位，三项都填了才转链（步骤见 pdd-zhuanlian-tutorial.md）
    pdd_app_key: str = ""
    pdd_app_secret: str = ""
    pdd_pid: str = ""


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
    # v3.0 的单套 AI 配置（ai_base_url / ai_model / ai_api_key）→ ai_profiles.layout
    legacy_ai = {k: raw.pop(k) for k in ("ai_base_url", "ai_model", "ai_api_key") if k in raw}
    if legacy_ai:
        changed = True
        if "ai_profiles" not in raw:
            raw["ai_profiles"] = {"layout": {
                "base_url": legacy_ai.get("ai_base_url") or DEFAULT_LAYOUT_PROFILE["base_url"],
                "model": legacy_ai.get("ai_model") or DEFAULT_LAYOUT_PROFILE["model"],
                "api_key": legacy_ai.get("ai_api_key") or "",
            }}
    # 排版提示词还是旧默认值的，换成支持占位符的新默认值（自己改过的不动）
    layout = raw.get("ai_layout")
    if isinstance(layout, dict) and layout.get("prompt") == LEGACY_LAYOUT_PROMPT:
        layout["prompt"] = DEFAULT_LAYOUT_PROMPT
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
            log("config.json 已升级到新格式，原文件备份为 config.json.bak")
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
