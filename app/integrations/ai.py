"""OpenAI 兼容的 Chat Completions 客户端。具体怎么用（提示词、结果校验）由流水线步骤决定。"""

import json


async def chat_completion(http, base_url, api_key, model, messages, temperature=0.3, timeout=25):
    resp = await http.post(
        base_url.rstrip("/") + "/chat/completions",
        json={"model": model, "temperature": temperature, "messages": messages},
        headers={"Authorization": "Bearer " + api_key},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = json.loads(resp.content.decode("utf-8", "replace"))
    return (data["choices"][0]["message"]["content"] or "").strip()
