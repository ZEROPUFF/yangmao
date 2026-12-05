"""配置：config.json 的结构定义（Pydantic）和带锁的读写。

config.json 按用途分组：qq（机器人）、server（管理台和推送口）、sources（线报来源）、rules（规则）、
filter（内容过滤、邀请链接、正文清理、去重）、convert（转链，每个平台单独开关和账号）、
send（发送格式和配图）、ai（接口、审核、排版）、text_replace（文字替换）。

- 加配置项：在对应分组里加一个字段并给默认值，旧的 config.json 不用改。
- v3 之前是平铺写法（app_id、ztk_appkey…都在最外层），启动时自动升级成分组写法，原文件备份为 config.json.bak。
- 程序运行中手动改了 config.json 也会生效（按文件修改时间自动重新读取）。
"""

import json
import os
import re
import shutil
import threading
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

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
    enabled: bool = False      # 这条规则命中的线报要不要过 AI 审核（还需全局 ai.review.enabled 打开）
    profile: str = ""          # 用哪套 AI 接口；留空用全局 ai.review.profile
    prompt: str = ""           # 审核标准；留空用全局 ai.review.prompt


class Rule(_Model):
    name: str
    enabled: bool = True
    label: str = ""  # 消息开头【】里的文字，留空用 name
    match: RuleMatch = Field(default_factory=RuleMatch)
    allow_text_only: bool | None = None  # 没链接/口令的纯文字帖发不发；留空跟随全局 filter.skip_no_action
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

# v3.3 之前的默认排版要求（没有步骤标记），配置里还是这段的会自动换成新的
LAYOUT_PROMPT_V2 = (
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

# 行首的 ■ ▶ 是给程序看的标记：■ 商品名（多个商品时分段），▶ 操作步骤。
# 程序会把步骤编号（①②③）、加粗、顶格，步骤之间空一行；标记本身不会发出去。
DEFAULT_LAYOUT_PROMPT = """你是QQ群线报排版助手，把线报原文整理成群消息正文。原文里的链接、口令已经换成〔链接1〕〔口令1〕这样的占位符。

只能用三种行，每行顶格：
▶ 步骤：用户要做的一个动作，写成「动词 + 必要的条件」，例如「▶ 领1.01-1券」「▶ 加购1件」「▶ 凑200-25满减」「▶ 下单」
■ 商品：原文有两个以上商品时，每个商品一行「■ 商品名 价格」；只有一个商品时不写■行
普通行：占位符单独一行，或者一两句注意事项、商品介绍（不加符号）

规则：
1. 步骤只能来自原文里明确写的动作（领券、凑单、加购、拍几件、进淘金币、复制口令、下单），原文没写的步骤一个都不能加；原文没提「券」就不能写领券
2. 每个▶步骤如果原文给了链接，就把那个〔链接N〕放在它的下一行；▶行本身不能是空的，也不能是注意事项
3. 多个商品时，每个商品的〔链接N〕紧跟在它的■行下面，不要再给每个商品写「▶ 购买」
4. 只有一个商品、原文最后给了下单链接时，用「▶ 下单」，下一行放链接
5. 「需跳转APP」「价格成立」「限新用户」这类提醒写成普通行，放在最后
6. 原文里的每个〔链接N〕〔口令N〕都要出现，而且只出现一次；不能编造占位符
7. 价格、数量、规格一字不改，不计算、不换算、不添加原文没有的内容；删掉表情、口水话和与标题重复的话
8. 不写标题、不写网址、不用Markdown、不写①②③编号（程序会编），正文 200 字以内

例1 原文：
猫砂合集❗领1.01-1券
〔链接1〕
福丸云顶茶香混合猫砂2.5kg
💰12.9
〔链接2〕
原味纯木薯猫砂10斤
💰5.9
〔链接3〕
*跳转app价格成立
输出：
▶ 领1.01-1券
〔链接1〕
■ 福丸云顶茶香混合猫砂2.5kg 12.9元
〔链接2〕
■ 原味纯木薯猫砂10斤 5.9元
〔链接3〕
需跳转APP价格才成立

例2 原文：
康夫F9高速吹风机，实付124元。
1️⃣ 需要凑200-25消费券满减
2️⃣ 右上角进入淘金币，加购1件
下单：
〔链接1〕
输出：
▶ 凑200-25消费券满减
▶ 右上角进入淘金币，加购1件
▶ 下单
〔链接1〕
康夫F9高速吹风机，实付124元。

例3 原文：
5399元 美的（Midea）旗舰店洗碗机
〔链接1〕
输出：
▶ 下单
〔链接1〕
美的（Midea）旗舰店洗碗机，5399元。

例4 原文：
特仑苏 纯牛奶200mL*10盒×2箱
领〔链接1〕
拍〔链接2〕
47.8元折23.9/箱
输出：
▶ 领券
〔链接1〕
▶ 拍下
〔链接2〕
特仑苏纯牛奶200mL*10盒×2箱，47.8元，折23.9/箱。

例5 原文：
到手价为14.15元 领券
〔链接1〕
加购
〔链接2〕
，下单，实付14.15元， 去购买
〔链接3〕
输出：
▶ 领券
〔链接1〕
▶ 加购
〔链接2〕
▶ 下单，实付14.15元
〔链接3〕"""


class AIReviewConfig(_Model):
    enabled: bool = False                      # 总开关；关掉后所有规则都不审核
    profile: str = "review"                    # 默认用哪套 AI 接口
    on_error: Literal["pass", "skip"] = "pass"  # AI 出错/超时/格式不对时：pass=放行，skip=不发
    prompt: str = DEFAULT_REVIEW_PROMPT        # 默认审核标准，规则可以单独覆盖
    max_chars: int = 1500                      # 送给 AI 的正文最多多少字
    retries: int = 1                           # 出错后重试几次，都失败才按 on_error 处理


class AILayoutConfig(_Model):
    enabled: bool = False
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


# 不带推广归属的官方网站，链接照常发（银行、运营商、政务这类）；子域名也算
DEFAULT_ALLOW_DOMAINS = [
    "cmbchina.com", "ccb.com", "icbc.com.cn", "abchina.com", "boc.cn", "bankcomm.com", "psbc.com", "spdb.com.cn",
    "cib.com.cn", "citicbank.com", "cebbank.com", "cmbc.com.cn", "pingan.com", "95516.com", "unionpay.com",
    "10086.cn", "189.cn", "10010.com", "gov.cn", "12306.cn",
]


class OwnLinksConfig(_Model):
    """只发自己的推广：发出去的链接、口令都得是自己转的，别人的归因一律去掉。
    - 京东 / 淘宝 / 拼多多链接：转成自己的；转链失败、平台关了或账号没填全的，去掉这个链接；
    - 原帖淘口令：解析成商品再换成自己的口令，换不了就去掉；
    - 其他网站的链接（美团、饿了么、抖音、微博、各种中转短链……）：去掉，allow_domains 里的除外；
    - 「美团 app 搜 222550」「吱口令」这类别人的搜索码：整条不发；
    - 正文提到「扫码」「二维码」的，不用原帖图片（图里多半是别人的码），改用转链拿到的商品图。
    去掉之后一个能用的入口都不剩的线报不发（处理结果「别人的推广」）。"""
    enabled: bool = True
    allow_domains: list[str] = Field(default_factory=lambda: list(DEFAULT_ALLOW_DOMAINS))
    search_codes: bool = True     # 拦别人的搜索码
    scan_no_images: bool = True   # 提到扫码的不用原帖图
    # 带二维码的线报整条不发：bank = 只管银行类（立减金、云闪付、信用卡……），all = 所有线报，off = 不管。
    # 判断依据：正文提到扫码 / 二维码 / 长按识别，或者原帖图片里识别出二维码（要装 opencv-python-headless）
    block_qr: Literal["off", "bank", "all"] = "bank"

    @field_validator("allow_domains")
    @classmethod
    def _clean_domains(cls, v):
        return [re.sub(r"^https?://", "", str(x).strip().lower()).strip("/") for x in v if str(x).strip()]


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
    interval: int | None = None   # 轮询间隔秒数；留空用 sources.poll_seconds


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


# ---------------- 按用途分组的配置 ----------------

class QQConfig(_Model):
    """QQ 官方机器人。group_openid 由群事件自动捕获，不用手填。"""
    app_id: str = ""
    app_secret: str = ""
    group_openid: str = ""   # 发线报（实时 / 汇总）的群；第一次捕获到的群
    # 聊天群：机器人被拉进的其他群。群友在这里 @机器人 发编号取链接，线报不往这里发
    chat_groups: list[str] = Field(default_factory=list)
    # 直发群：所有通过过滤的线报马上单条发（带链接 / 口令），不进汇总；急单、汇总、定时推送不往这里发。
    # 要在管理台设成「直发群」才发，群主还要在群设置里打开机器人的主动消息
    full_groups: list[str] = Field(default_factory=list)
    ignored_groups: list[str] = Field(default_factory=list)   # 管理台设成「不用」的群，不再自动记成聊天群


class ServerConfig(_Model):
    """管理台和 /push 推送口（同一个端口）。改地址或端口要重启。"""
    host: str = "127.0.0.1"
    port: int = 18080
    push_key: str = ""   # /push 的密钥；留空则拒绝所有推送


class SourcesConfig(_Model):
    poll_seconds: int = 60   # 默认拉取间隔；来源自己设了 interval 的用自己的
    items: list[SourceConfig] = Field(default_factory=lambda: [SourceConfig(**s) for s in DEFAULT_SOURCES])


class FilterConfig(_Model):
    """命中规则之后的内容过滤。"""
    skip_no_action: bool = True    # 没链接/口令/小程序的纯文字帖不发（规则可以单独覆盖）
    min_prose_chars: int = 12      # 没链接、有效文字又少于这么多字的不发
    roundup: bool = True           # 合集帖（链接多、又没有具体商品）发不发
    roundup_min_links: int = 3     # 链接数达到这个数且没有具体商品，算合集帖
    aff: AffFilterConfig = Field(default_factory=AffFilterConfig)        # 别人的邀请链接
    noise: NoiseFilterConfig = Field(default_factory=NoiseFilterConfig)  # 正文清理（版规、自动提示）
    dedupe: DedupeConfig = Field(default_factory=DedupeConfig)           # 去重
    own: OwnLinksConfig = Field(default_factory=OwnLinksConfig)           # 只发自己的推广


class ZhetaokeConfig(_Model):
    appkey: str = ""   # 折淘客 AppKey，京东、淘宝、拼多多转链都走折淘客


class JDConvertConfig(_Model):
    enabled: bool = True
    union_id: str = ""
    with_jkl: bool = False   # 链接下面再附一行京口令（默认不附：只发链接）


class LandingConfig(_Model):
    """淘宝领券落地页（可选）：转链成功后在自己的 Cloudflare Worker 上生成一个短链接，
    打开是券面额、券后价、倒计时和「一键复制淘口令」的页面。Worker 代码在 tools/landing/worker.js。"""
    enabled: bool = False
    base_url: str = ""        # Worker 的地址，例如 https://quan.example.com
    api_token: str = ""       # 和 Worker 里的 TOKEN 一样，用来生成短链接
    # 淘宝链接优先发落地页，生成不了再发淘口令。all = 所有消息都用；reply = 只在 @机器人 取链接的回复里用
    where: Literal["reply", "all"] = "all"
    keep_tpwd: bool = False   # 落地页链接下面再附一行淘口令（默认不附：有落地页就只发链接）


class TaobaoConvertConfig(_Model):
    enabled: bool = True
    sid: str = ""                                 # 折淘客里的淘宝授权 SID（导购）
    pid: str = ""                                 # 淘宝联盟推广位 mm_xxx_xxx_xxx
    link_mode: Literal["tpwd", "link"] = "tpwd"   # tpwd = 只发淘口令；link = 链接 + 淘口令
    landing: LandingConfig = Field(default_factory=LandingConfig)


class PddConvertConfig(_Model):
    """自己在拼多多开放平台建的应用 + 多多进宝推广位。PID 要先备案，且只在一台机器上调用。"""
    enabled: bool = True
    app_key: str = ""
    app_secret: str = ""
    pid: str = ""


class ConvertConfig(_Model):
    """转链：总开关 + 每个平台各自的开关和账号。某个平台关掉或账号没填，它的链接原样发出去。"""
    enabled: bool = True
    max_links: int = 5   # 每条线报最多转链、发送几个链接（按原文顺序，店铺链接不算）
    zhetaoke: ZhetaokeConfig = Field(default_factory=ZhetaokeConfig)
    jd: JDConvertConfig = Field(default_factory=JDConvertConfig)
    taobao: TaobaoConvertConfig = Field(default_factory=TaobaoConvertConfig)
    pdd: PddConvertConfig = Field(default_factory=PddConvertConfig)


class SendConfig(_Model):
    # markdown = 文字、可点链接和所有图片合成一条消息；classic = 第一张图配文字，其余图各发一条
    format: Literal["markdown", "classic"] = "markdown"
    images: bool = True              # 配图；关掉只发文字
    post_images: bool = True         # 原帖有图就用原帖的图，没有再用转链拿到的商品图
    max_images: int = 3
    md_image_width: int = 150        # Markdown 里每张图的显示宽度（px），高度按原图比例
    md_image_max_height: int = 200   # 显示高度上限（px），长图会按这个再缩小
    # 标题、汇总、时段选品里价格后面加单价（按件 / 每斤 / 每 100ml），例如「19.9元（0.83元/包）」
    unit_price: bool = True
    # realtime = 每条线报单独发；digest = 定时发汇总（时效性强的照样实时发），群友 @机器人 发编号取链接
    mode: Literal["realtime", "digest"] = "realtime"
    digest: "DigestConfig" = Field(default_factory=lambda: DigestConfig())


DEFAULT_URGENT_KEYWORDS = ["0点", "零点", "整点", "限量", "手慢", "速度", "速领", "速冲", "秒杀", "bug", "BUG"]


class DigestConfig(_Model):
    """汇总模式。线报先攒着，每 interval_minutes 分钟（按整点对齐，例如 :00 和 :30）发一条汇总，
    每条一行：编号、标题、价格，按商品类别分组。群友 @机器人 发编号，机器人回复这一条的步骤和链接（这时才转链）。"""
    interval_minutes: int = Field(30, ge=5, le=240)
    # 这些大类、或标题里有这些词的，不进汇总，直接实时发
    urgent_categories: list[str] = Field(default_factory=lambda: ["羊毛福利"])
    urgent_keywords: list[str] = Field(default_factory=lambda: list(DEFAULT_URGENT_KEYWORDS))
    max_lines: int = Field(40, ge=5, le=200)   # 一条汇总最多列几条，多出来的只写「还有 N 条」
    keep_hours: int = Field(24, ge=1, le=72)   # 编号多久内能取链接
    # 汇总最后一行，{code} 换成这一批的第一个编号
    footer: str = "想要哪条：进「线报群 · 羊毛茶水间」（群号 1138447334）@我 发编号，例如 {code}"


SendConfig.model_rebuild()


class AIConfig(_Model):
    """AI 接口可以配多套（名字随意），审核和排版按名字引用。"""
    profiles: dict[str, AIProfile] = Field(default_factory=lambda: {"layout": AIProfile(**DEFAULT_LAYOUT_PROFILE)})
    review: AIReviewConfig = Field(default_factory=AIReviewConfig)
    layout: AILayoutConfig = Field(default_factory=AILayoutConfig)


class ClassifyConfig(_Model):
    """商品分类（统计面板、汇总按它分组）。先按关键词表认（app/pipeline/classify.py），认不出再问 AI。"""
    enabled: bool = True
    ai: bool = True            # 关键词认不出时问 AI
    ai_profile: str = "zhipu"  # 用哪套 AI 接口（建议用免费的智谱 glm-4-flash）
    # 商品大类白名单：只发这些大类的线报（如 "个护"、"零食"）。空 = 不限。未分类的线报也算不在白名单里
    whitelist: list[str] = Field(default_factory=list)


class StorageConfig(_Model):
    """data.db 里的处理记录保留多久。"""
    records_days: int = Field(30, ge=1, le=365)   # 每条线报的处理记录（数据页「处理记录」）保留天数


# ---------------- 定时推送 ----------------

class PushLink(_Model):
    """定时推送里的一个领券入口。
    meituan / eleme：按活动 ID 用折淘客生成（复用淘宝 SID），每天凌晨自动重新生成，失败沿用上次的；
    manual：手填（滴滴、花小猪这类没有接口的），京东 / 淘宝 / 拼多多链接发送前会换成自己的推广链接。"""
    enabled: bool = True
    kind: Literal["meituan", "eleme", "manual"] = "manual"
    name: str = ""          # 显示的名字，例如「美团外卖 天天神券」
    act_id: str = ""        # 美团 actId / 饿了么 activity_id
    # 美团：1 / 2 = H5 短链（QQ 里能点），5 = 团口令，4 = 小程序路径（QQ 里点不开，以后发微信用）
    # 饿了么：tb_word = 淘宝口令（打开淘宝进闪购），ele_word = 闪购 App 口令，h5 = 网页短链
    link_type: str = "1"
    url: str = ""           # manual：链接或口令原文


class PushSlot(_Model):
    """一个时段：到点往发线报的群发一条。正文有多个版本时按顺序轮换。"""
    enabled: bool = True
    name: str = "新时段"
    time: str = "08:00"
    days: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5, 6, 7])   # 星期几发：1=周一 … 7=周日
    title: str = ""                                    # 第一行，加粗放大
    texts: list[str] = Field(default_factory=list)     # 正文的几个版本，轮换着发；留空只发标题和领券入口
    links: list[PushLink] = Field(default_factory=list)
    # 时段选品：末尾附上最近 pick_hours 小时里标题命中这些场景词组的线报（按价格从低到高，最多 pick_max 条）
    scenes: list[str] = Field(default_factory=list)
    pick_hours: int = Field(6, ge=1, le=48)
    pick_max: int = Field(10, ge=1, le=20)

    @model_validator(mode="before")
    @classmethod
    def _default_scenes(cls, data):
        # 升级前存下的默认时段还没有 scenes：按名字补上默认的场景
        if isinstance(data, dict) and "scenes" not in data and data.get("name") in DEFAULT_SLOT_SCENES:
            data = {**data, "scenes": list(DEFAULT_SLOT_SCENES[data["name"]])}
        return data

    @field_validator("time")
    @classmethod
    def _time(cls, v):
        return _check_hhmm(v)

    @field_validator("days")
    @classmethod
    def _days(cls, v):
        if any(d not in range(1, 8) for d in v):
            raise ValueError("星期只能是 1（周一）到 7（周日）")
        return sorted(set(v))


def _check_hhmm(v):
    v = str(v or "").strip()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        raise ValueError("时刻要写成 07:30 这样的 24 小时制")
    return v


def _ml(act, name, lt="1"):
    return {"kind": "meituan", "name": name, "act_id": str(act), "link_type": lt}


def _el(act, name, lt="tb_word"):
    return {"kind": "eleme", "name": name, "act_id": str(act), "link_type": lt}


_TAXI = {"kind": "manual", "name": "🚗 滴滴打车券", "url": ""}
DEFAULT_SLOT_SCENES = {"早餐和打车": ["早餐咖啡", "出行"], "午餐外卖": ["外卖快餐"],
                       "晚餐和下班打车": ["外卖快餐", "出行"], "夜宵": ["晚间囤货"]}
DEFAULT_PUSH_SLOTS = [
    {"name": "早餐和打车", "time": "07:30", "title": "☀️ 早上好，出门先领券",
     "texts": ["早餐咖啡别原价，先领红包再下单", "上班路上点份早餐，领完券再付款更划算"],
     "links": [_ml(33, "🍱 美团外卖 天天神券"), _el(10144, "🛵 淘宝闪购 天天领红包"), _TAXI]},
    {"name": "午餐外卖", "time": "11:00", "title": "🍱 午饭时间，外卖红包先领",
     "texts": ["点外卖前先领一圈红包，能叠加的都叠上", "午饭别原价，先领券"],
     "links": [_ml(33, "🍱 美团外卖 天天神券"), _ml(7, "🎉 美团外卖节"), _el(10144, "🛵 淘宝闪购 天天领红包"),
               _el(12698, "🛍️ 闪购品牌日")]},
    {"name": "晚餐和下班打车", "time": "17:30", "title": "🌆 下班啦，晚饭和打车券",
     "texts": ["下班打车、点晚饭，先领券", "晚饭点外卖记得先领红包"],
     "links": [_ml(33, "🍱 美团外卖 天天神券"), _el(10144, "🛵 淘宝闪购 天天领红包"), _TAXI]},
    {"name": "夜宵", "time": "21:00", "title": "🌙 夜宵时间",
     "texts": ["饿了就点，闪购红包先领", "夜宵、零食、日用品，闪购半小时送到"],
     "links": [_ml(273, "⚡ 美团闪购红包"), _el(12698, "🛍️ 闪购品牌日"), _el(10144, "🛵 淘宝闪购 天天领红包")]},
]
for _x in DEFAULT_PUSH_SLOTS:
    _x["scenes"] = list(DEFAULT_SLOT_SCENES[_x["name"]])


DEFAULT_SCENES = {
    "早餐咖啡": ["咖啡", "瑞幸", "库迪", "星巴克", "Manner", "幸运咖", "早餐", "麦当劳", "肯德基", "KFC", "汉堡",
             "三明治", "帕尼尼", "豆浆", "包子", "饭团"],
    "出行": ["滴滴", "打车", "花小猪", "高德打车", "曹操出行", "T3出行", "单车", "骑行卡", "地铁", "公交"],
    "外卖快餐": ["外卖", "美团", "饿了么", "闪购", "京东外卖", "麦当劳", "肯德基", "KFC", "汉堡王", "德克士",
             "塔斯汀", "必胜客", "华莱士", "达美乐", "米饭", "盖饭", "套餐"],
    "下午茶": ["奶茶", "茶饮", "喜茶", "蜜雪冰城", "霸王茶姬", "古茗", "茶百道", "奈雪", "沪上阿姨", "咖啡", "瑞幸",
            "库迪", "蛋糕", "甜品", "冰淇淋"],
    "晚间囤货": ["纸巾", "抽纸", "卷纸", "湿巾", "洗衣液", "洗衣凝珠", "牙膏", "洗发水", "沐浴露", "垃圾袋",
             "大米", "食用油", "挂面", "方便面", "牛奶", "鸡蛋", "日用"],
}


class ScheduleConfig(_Model):
    """定时推送：按时段往发线报的群发固定的领券入口（早餐、外卖、打车……）。汇总模式下照发，不进汇总。"""
    enabled: bool = False
    slots: list[PushSlot] = Field(default_factory=lambda: [PushSlot(**x) for x in DEFAULT_PUSH_SLOTS])
    # 场景词组：时段选品按标题里有没有这些词挑线报，在管理台可以改、可以加
    scenes: dict[str, list[str]] = Field(default_factory=lambda: {k: list(v) for k, v in DEFAULT_SCENES.items()})
    refresh_at: str = "04:00"                     # 每天几点重新生成美团 / 饿了么链接
    late_minutes: int = Field(30, ge=1, le=240)   # 程序重启错过了时刻，晚多久以内还补发

    @field_validator("refresh_at")
    @classmethod
    def _refresh_at(cls, v):
        return _check_hhmm(v)


class WechatConfig(_Model):
    """微信渠道（默认关）：线报、汇总、定时推送各多渲染一份微信版文案（纯文字，淘宝发淘口令，链接直接写进去），
    存进管理台「微信」页一键复制；填了企业微信群机器人 webhook 的话同时推过去，在手机上长按复制、转发到微信群。
    微信版只做渲染，入库、转链、过滤和 QQ 共用；美团 / 饿了么链接按下面的类型另外生成、另外缓存。"""
    enabled: bool = False
    webhook: str = ""          # 企业微信群机器人地址 https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…（只填 key 也行）
    posts: bool = True         # 每条马上发的线报（实时模式的、汇总模式下的急单）
    digest: bool = True        # 汇总（汇总模式下 QQ 发汇总时，微信版直接带链接，只列 digest_max 条）
    schedule: bool = True      # 定时推送
    digest_max: int = Field(10, ge=1, le=30)
    # 美团：1 / 2 = H5 短链，5 = 团口令，4 = 小程序路径；饿了么：ele_word = 闪购 App 口令，tb_word = 淘宝口令，h5 = 网页短链
    meituan_link_type: str = "1"
    eleme_link_type: str = "ele_word"


class PriceJudgeConfig(_Model):
    """价格判定：按线报 ID 查线报酷的近 90 天价格档次。best / near 走急单立即推发报群；good 发普通帖并加一行判定。
    接口超时（3 秒）或失败时照原流程发。关掉后不再调用接口。"""
    enabled: bool = True


class Settings(_Model):
    qq: QQConfig = Field(default_factory=QQConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    rules: list[Rule] = Field(default_factory=lambda: [Rule(**r) for r in DEFAULT_RULES])
    filter: FilterConfig = Field(default_factory=FilterConfig)
    convert: ConvertConfig = Field(default_factory=ConvertConfig)
    send: SendConfig = Field(default_factory=SendConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    text_replace: TextReplaceConfig = Field(default_factory=TextReplaceConfig)   # 变体还原 / 发出前替换
    storage: StorageConfig = Field(default_factory=StorageConfig)               # 处理记录保留多久
    classify: ClassifyConfig = Field(default_factory=ClassifyConfig)            # 商品分类
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)            # 定时推送
    wechat: WechatConfig = Field(default_factory=WechatConfig)                  # 微信渠道（文案 + 企业微信推送）
    price_judge: "PriceJudgeConfig" = Field(default_factory=lambda: PriceJudgeConfig())   # 价格判定（急单）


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
    changed |= _group_flat_keys(raw)
    changed |= _upgrade_layout_prompt(raw)
    return raw, changed


def _upgrade_layout_prompt(raw):
    """排版要求还是旧默认值的，换成新默认值（自己改过的不动）。返回是否有改动。
    管理台保存时也要过一遍：旧页面没刷新就保存，会把旧默认值写回来。"""
    layout = (raw.get("ai") or {}).get("layout") if isinstance(raw.get("ai"), dict) else None
    if isinstance(layout, dict) and layout.get("prompt") in (LEGACY_LAYOUT_PROMPT, LAYOUT_PROMPT_V2):
        layout["prompt"] = DEFAULT_LAYOUT_PROMPT
        return True
    return False


# 旧的平铺写法 → 分组写法：(旧字段, 新位置)
_FLAT_TO_GROUPED = [
    ("app_id", "qq.app_id"), ("app_secret", "qq.app_secret"), ("group_openid", "qq.group_openid"),
    ("push_host", "server.host"), ("push_port", "server.port"), ("push_key", "server.push_key"),
    ("xianbao_poll_seconds", "sources.poll_seconds"),
    ("skip_no_action", "filter.skip_no_action"), ("min_prose_chars", "filter.min_prose_chars"),
    ("enable_roundup", "filter.roundup"), ("roundup_min_links", "filter.roundup_min_links"),
    ("aff_filter", "filter.aff"), ("noise_filter", "filter.noise"), ("dedupe", "filter.dedupe"),
    ("enable_convert", "convert.enabled"), ("max_links_per_post", "convert.max_links"),
    ("ztk_appkey", "convert.zhetaoke.appkey"), ("jd_union_id", "convert.jd.union_id"),
    ("ztk_sid_tb", "convert.taobao.sid"), ("tb_pid", "convert.taobao.pid"), ("tb_link_mode", "convert.taobao.link_mode"),
    ("pdd_app_key", "convert.pdd.app_key"), ("pdd_app_secret", "convert.pdd.app_secret"), ("pdd_pid", "convert.pdd.pid"),
    ("send_format", "send.format"), ("enable_image", "send.images"), ("post_images", "send.post_images"),
    ("max_images_per_post", "send.max_images"), ("md_image_width", "send.md_image_width"),
    ("md_image_max_height", "send.md_image_max_height"),
    ("ai_profiles", "ai.profiles"), ("ai_review", "ai.review"), ("ai_layout", "ai.layout"),
    ("enable_ai_layout", "ai.layout.enabled"),   # 要排在 ai_layout 后面，放进搬过去的 layout 里
]


def _group_flat_keys(raw):
    """把最外层的旧字段搬进对应分组。新位置已经有值的不覆盖。返回是否有改动。"""
    changed = False
    if isinstance(raw.get("sources"), list):   # 旧写法 sources 是来源列表，现在是 {poll_seconds, items}
        raw["sources"] = {"items": raw["sources"]}
        changed = True
    for old, new in _FLAT_TO_GROUPED:
        if old not in raw:
            continue
        value = raw.pop(old)
        changed = True
        *path, last = new.split(".")
        node = raw
        for key in path:
            if not isinstance(node.get(key), dict):
                node[key] = {}
            node = node[key]
        node.setdefault(last, value)
    return changed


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
            _upgrade_layout_prompt(data)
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
