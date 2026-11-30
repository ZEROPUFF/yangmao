"""OpenAI 兼容的 Chat Completions 客户端。具体怎么用（提示词、结果校验）由流水线步骤决定。"""

import json


class AIError(Exception):
    pass


class AIConfigError(AIError):
    """配置问题（接口不存在、没填完整），重试没有意义。"""


def get_profile(settings, name):
    """按名字取一套 AI 接口配置；不存在或没填完整时抛 AIConfigError。"""
    profile = settings.ai.profiles.get(name or "")
    if profile is None:
        raise AIConfigError(f"ai.profiles 里没有名为「{name}」的接口配置")
    if not profile.usable:
        raise AIConfigError(f"AI 接口「{name}」的 base_url / model / api_key 没填完整")
    return profile


async def chat(http, profile, messages, temperature=None):
    resp = await http.post(
        profile.base_url.strip().rstrip("/") + "/chat/completions",
        json={
            "model": profile.model.strip(),
            "temperature": profile.temperature if temperature is None else temperature,
            "messages": messages,
        },
        headers={"Authorization": "Bearer " + profile.api_key.strip()},
        timeout=profile.timeout,
    )
    if resp.status_code != 200:
        raise AIError(f"HTTP {resp.status_code} {resp.text[:200]}")
    try:
        data = json.loads(resp.content.decode("utf-8", "replace"))
        return (data["choices"][0]["message"].get("content") or "").strip()
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise AIError(f"返回格式无法解析: {e}; {resp.text[:200]}") from e
