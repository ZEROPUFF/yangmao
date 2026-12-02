"""从标题算单价：「维达抽纸 3层100抽×24包 19.9元」→ 0.83元/包。

单位按这个顺序选：
  1. 件数（包、瓶、盒、箱……）：每件多少钱；「250ml×24盒×2箱」按最先出现的单位算总件数（48 盒）；
  2. 只有重量：每斤（g、kg、斤、公斤都换算成斤）；
  3. 只有容量：每 100ml（L 换算成 ml）。
「拍2件」「2件」「两件」写在价格前后的，价格是这几件的总价，件数跟着乘。
算不准的不算，返回 None：标题本来就是单价（0.9元/条）、有好几个价格、「第二件 0 元 / 半价」、算出来离谱的。
"""

import re

from .classify import parse_price

CN_NUM = {"一": 1, "二": 2, "两": 2, "俩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_N = r"(\d+(?:\.\d+)?|[一二两俩三四五六七八九十])"
COUNT_UNITS = ("包|瓶|盒|箱|提|卷|袋|支|片|条|罐|桶|块|个|只|根|颗|粒|双|套|听|杯|贴|张|本|枚|台|对|斤装|连包|抽包|"
               "大包|小包|件套|件装")
SIZE_UNITS = r"(kg|KG|Kg|千克|公斤|g|G|克|斤|ml|ML|mL|毫升|L|l|升)"
_MUL = r"\s*[*×xX✖]\s*"

# 规格写法：「500g×2袋」「250ml*24盒」「3kg」「24包」「×12卷」
_SIZE_RE = re.compile(_N + r"\s*" + SIZE_UNITS + r"(?![A-Za-z])")
_COUNT_RE = re.compile(r"(?:" + _MUL + r")?" + _N + r"\s*(" + COUNT_UNITS + r")")
_SIZE_TIMES_RE = re.compile(_N + r"\s*" + SIZE_UNITS + _MUL + r"(\d+)(?!\s*(?:" + COUNT_UNITS + r"|" + SIZE_UNITS + r"))")
# 价格是几件的总价：「拍2件」「2件19.9元」「两件」
_ITEMS_RE = re.compile(r"(?:拍|买|下单|共|合|到手)?\s*" + _N + r"\s*件(?![装套])")
_SKIP_RE = re.compile(r"第[二2两三3]件|半价|任选|[2-9]选1|\d+选\d+|第二份|买\d+送\d+|买一送一|加\d+元|\+\d+(?:\.\d+)?元|阶梯|起$")
_PRICE_ALL_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")


def _num(s):
    return float(CN_NUM.get(s, s) if s in CN_NUM else s)


def _fmt(v):
    if v >= 100:
        s = f"{v:.0f}"
    elif v >= 10:
        s = f"{v:.1f}"
    else:
        s = f"{v:.2f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _jin(value, unit):
    u = unit.lower()
    if u in ("kg", "千克", "公斤"):
        return value * 2
    if u in ("g", "克"):
        return value / 500
    return value   # 斤


def _ml(value, unit):
    return value * 1000 if unit.lower() in ("l", "升") else value


def unit_price(title):
    """返回 {"value": 单价, "unit": "包" / "斤" / "100ml", "text": "0.83元/包"}；算不出返回 None。"""
    title = (title or "").replace("（", "(").replace("）", ")")
    price, per_unit = parse_price(title)
    if price is None or per_unit or price <= 0:
        return None
    prices = {float(p) for p in _PRICE_ALL_RE.findall(title)}
    if len(prices) > 1 or _SKIP_RE.search(title):
        return None
    # 几件的总价
    items = 1.0
    m = _ITEMS_RE.search(title)
    if m:
        items = _num(m.group(1))
        if not 1 <= items <= 20:
            return None
    # 1. 件数
    counts = [(_num(n), u.replace("装", "").replace("大", "").replace("小", "").replace("连", "").replace("抽", "")
               or u) for n, u in _COUNT_RE.findall(title)]
    counts = [(n, u) for n, u in counts if n > 0]
    if counts:
        unit = counts[0][1]
        total = 1.0
        for n, _ in counts:
            total *= n
        total *= items
        if total <= 1 and items == 1:
            return None   # 「1瓶」这种算出来就是总价，没意思
        return _result(price / total, unit)
    # 「牙膏 120g 两件 9.9元」：写了几件、没写包 / 瓶的，按每件算，比每斤直观
    if items > 1:
        return _result(price / items, "件")
    # 2. 重量 / 3. 容量
    sizes = _SIZE_RE.findall(title)
    if len(sizes) != 1:
        return None
    n, unit = _num(sizes[0][0]), sizes[0][1]
    times = 1.0
    t = _SIZE_TIMES_RE.search(title)
    if t:
        times = _num(t.group(3))
    total_items = times * items
    if unit.lower() in ("ml", "毫升", "l", "升"):
        ml = _ml(n, unit) * total_items
        return _result(price / ml * 100, "100ml") if ml >= 50 else None
    jin = _jin(n, unit) * total_items
    return _result(price / jin, "斤") if jin >= 0.2 else None


def _result(value, unit):
    if not (0.005 <= value <= 5000):
        return None
    text = f"{_fmt(value)}元/{unit}"
    return {"value": round(value, 4), "unit": unit, "text": text}


def with_unit_price(title):
    """标题里价格后面加上单价：「… 19.9元」→「… 19.9元（0.83元/包）」。算不出原样返回。"""
    up = unit_price(title)
    if not up:
        return title
    m = _PRICE_ALL_RE.search(title)
    if not m:
        return f"{title}（{up['text']}）"
    return f"{title[:m.end()]}（{up['text']}）{title[m.end():]}"


def price_with_unit(price_text, title):
    """汇总、选品里「19.9元」后面加单价：「19.9元（0.83元/包）」。"""
    up = unit_price(title)
    if not up or not price_text:
        return price_text
    return f"{price_text}（{up['text']}）"
