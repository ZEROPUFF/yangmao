import json
from urllib.parse import parse_qs

from fastapi import Request


async def read_body(request: Request) -> dict:
    """请求体：优先按 JSON 解析，不是 JSON 再按表单解析（兼容各种推送脚本）。"""
    raw = (await request.body()).decode("utf-8", "replace")
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        data = {k: v[0] for k, v in parse_qs(raw).items()}
    return data if isinstance(data, dict) else {}


def get_svc(request: Request):
    return request.app.state.svc
