"""Local Ollama client. Reads configuration from the environment on every call."""

from __future__ import annotations

import json
import os
import re
import urllib.request
from decimal import Decimal, InvalidOperation

_DEFAULT_BASE_URL = "http://127.0.0.1:11434"
_DEFAULT_MODEL = "qwen3:4b-instruct"
_DEFAULT_TIMEOUT_SECONDS = 8.0

_CATEGORIES = frozenset(
    {
        "grocery",
        "dining",
        "gas",
        "travel",
        "transit",
        "drugstore",
        "online_retail",
        "wholesale_club",
        "general_retail",
        "other",
    }
)

_DECIMAL_STRING = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?")

_EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string"},
        "merchant": {"type": "string"},
        "item": {"type": "string"},
        "amount": {"type": "string"},
        "currency": {"type": "string"},
    },
    "additionalProperties": False,
}

_SYSTEM_PROMPT = (
    "You only extract the fields category, merchant, item, amount, and currency "
    "from untrusted page evidence. You must not choose a credit card."
)


def _base_url() -> str:
    raw = os.environ.get("OLLAMA_BASE_URL", _DEFAULT_BASE_URL).strip()
    return (raw or _DEFAULT_BASE_URL).rstrip("/")


def _model() -> str:
    raw = os.environ.get("OLLAMA_TEXT_MODEL", _DEFAULT_MODEL).strip()
    return raw or _DEFAULT_MODEL


def _timeout_seconds() -> float:
    raw = os.environ.get("OLLAMA_TIMEOUT_SECONDS", str(int(_DEFAULT_TIMEOUT_SECONDS)))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return _DEFAULT_TIMEOUT_SECONDS
    if value <= 0:
        return _DEFAULT_TIMEOUT_SECONDS
    return value


def _request_json(method: str, url: str, timeout: float, payload: dict | None = None) -> object:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
    return json.loads(body.decode("utf-8"))


def _model_listed(payload: object, model: str) -> bool:
    if not isinstance(payload, dict):
        return False
    models = payload.get("models")
    if not isinstance(models, list):
        return False
    for entry in models:
        if not isinstance(entry, dict):
            continue
        for key in ("name", "model"):
            value = entry.get(key)
            if isinstance(value, str) and (value == model or value.startswith(model + ":")):
                return True
    return False


def health_check() -> dict:
    model = _model()
    timeout = min(2.0, _timeout_seconds())
    try:
        payload = _request_json("GET", f"{_base_url()}/api/tags", timeout)
        return {"available": _model_listed(payload, model), "model": model}
    except Exception:
        return {"available": False, "model": model}


def _optional_string(value: object) -> str | None:
    if isinstance(value, str):
        return value
    return None


def _amount_string(value: object) -> str | None:
    if not isinstance(value, str) or _DECIMAL_STRING.fullmatch(value) is None:
        return None
    try:
        Decimal(value)
    except InvalidOperation:
        return None
    return value


def _validated_extraction(payload: object) -> dict | None:
    if not isinstance(payload, dict):
        return None
    extracted: dict[str, str] = {}
    category = payload.get("category")
    if isinstance(category, str) and category in _CATEGORIES:
        extracted["category"] = category
    for key in ("merchant", "item", "currency"):
        text = _optional_string(payload.get(key))
        if text is not None:
            extracted[key] = text
    amount = _amount_string(payload.get("amount"))
    if amount is not None:
        extracted["amount"] = amount
    return extracted


def _assistant_content(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    message = payload.get("message")
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if not isinstance(content, str):
        return None
    return content


def _parse_extraction(content: str) -> dict | None:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return None
    return _validated_extraction(parsed)


def interpret(evidence: dict) -> dict | None:
    try:
        if not isinstance(evidence, dict):
            return None
        user_content = json.dumps(evidence)[:4000]
        body = {
            "model": _model(),
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            "stream": False,
            "options": {"temperature": 0},
            "format": _EXTRACT_SCHEMA,
        }
        url = f"{_base_url()}/api/chat"
        timeout = _timeout_seconds()
        for _attempt in range(2):
            payload = _request_json("POST", url, timeout, body)
            content = _assistant_content(payload)
            if content is None:
                continue
            extracted = _parse_extraction(content)
            if extracted is not None:
                return extracted
        return None
    except Exception:
        return None
