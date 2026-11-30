"""来源的统一接口。

每个来源只做一件事：把自己网站的数据转换成 Item。后面的规则、转链、排版、发送全部共用。

加一个新来源：
  1. 在 sources/ 下新建一个文件，写一个继承 PollSource 的类，实现 fetch()；
  2. 在 sources/__init__.py 的 SOURCE_TYPES 里注册类型名；
  3. 在 config.json 的 sources 里加一项 {"id": "...", "type": "类型名", "name": "..."}。
"""

from dataclasses import dataclass, field


@dataclass
class Item:
    source: str            # 来源 id（对应 config.json sources[].id）
    source_id: str         # 在该来源内唯一的编号
    title: str
    text: str              # 正文（原样，未清洗）
    cursor: str            # 处理完这条之后，该来源的进度记到哪里
    category: str = ""     # 来源网站自己的分类名（如线报酷的「好单线报」「赚客吧」），规则可按它筛选
    url: str | None = None           # 原帖地址
    images: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)  # 原始数据，排查问题用

    @property
    def ref(self):
        """日志里指代这条线报的写法。"""
        return f"线报 {self.source}#{self.source_id}"


@dataclass
class FetchResult:
    items: list[Item]                 # 按时间从旧到新排好的新内容
    baseline: str | None = None       # 首次运行时只记录进度、不发历史内容，此时填这里


class PollSource:
    """定时拉取型来源。子类设置 type 并实现 fetch()。"""

    type = ""

    def __init__(self, cfg):
        self.id = cfg.id
        self.name = cfg.name or cfg.id
        self.cfg = cfg

    async def fetch(self, svc, cursor) -> FetchResult:
        """cursor 是上次记录的进度（首次运行为 None），返回之后的新内容。"""
        raise NotImplementedError

    async def fetch_detail(self, svc, item) -> tuple[str | None, list[str]]:
        """原帖详情：(正文, 图片)。列表接口给的正文常常不完整（没换行、链接和文字粘在一起），也不带图，
        只对要发出去的线报才调用（通常要再请求一次详情页）。拿不到更好的正文时返回 None，沿用 item.text。"""
        return None, list(item.images)
