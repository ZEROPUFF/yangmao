"""文字替换：两个方向，表都在 config.json 的 text_replace 里。

- normalize（收进来时）：原帖里的变体写法还原成本字（例如「亓」→「元」），
  这样规则关键词、价格识别、AI 审核看到的都是正常文字。
- obfuscate（发出去前）：把本字换成变体写法（例如「元」→「亓」）。
  链接、淘口令/京口令所在的片段不替换，否则会失效。

替换按「最长的词优先」一次扫描完成，替换出来的结果不会被再次替换。
"""

import re

from .text import TKL_TEXT_RE, URL_RE

_PROTECT_RE = re.compile(f"(?:{URL_RE.pattern})|(?:{TKL_TEXT_RE.pattern})")
_cache = {}


def _compile(mapping):
    key = tuple(sorted(mapping.items()))
    pat = _cache.get(key)
    if pat is None:
        words = sorted((k for k in mapping if k), key=len, reverse=True)
        pat = re.compile("|".join(map(re.escape, words))) if words else None
        _cache[key] = pat
    return pat


def apply_map(text, mapping):
    """按映射表替换，跳过链接和口令片段。"""
    if not text or not mapping:
        return text
    pat = _compile(mapping)
    if pat is None:
        return text
    out, last = [], 0
    for m in _PROTECT_RE.finditer(text):
        out.append(pat.sub(lambda x: mapping[x.group(0)], text[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(pat.sub(lambda x: mapping[x.group(0)], text[last:]))
    return "".join(out)


_noise_cache = {}


def strip_noise(settings, text):
    """删掉正文里的套话（config.json 的 filter.noise.patterns），删完把多出来的空白收一收。"""
    cfg = settings.filter.noise
    if not text or not cfg.enabled or not cfg.patterns:
        return text
    key = tuple(cfg.patterns)
    pat = _noise_cache.get(key)
    if pat is None:
        pat = re.compile("|".join(f"(?:{p})" for p in cfg.patterns), re.S)
        _noise_cache[key] = pat
    out = pat.sub(" ", text)
    return re.sub(r"[ \t]{2,}", " ", out).strip() if out != text else text


def normalize(settings, text):
    cfg = settings.text_replace
    return apply_map(text, cfg.normalize_map) if cfg.normalize else text


def obfuscate(settings, text):
    cfg = settings.text_replace
    return apply_map(text, cfg.obfuscate_map) if cfg.obfuscate else text
