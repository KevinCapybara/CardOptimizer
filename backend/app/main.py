"""CardOptimizer HTTP API. Loopback only."""

from __future__ import annotations

import os
import re
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.catalog import CatalogError, load_catalog
from app.models import AnalysisContext
from app.ollama import CATEGORIES, OllamaError, choose_cards, health_check, interpret_image
from app.optimizer import evaluate_cards, recommendation_for


CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "cards.json"
WORKSPACE = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    env_path = WORKSPACE / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key.startswith("OLLAMA_") and key not in os.environ:
            os.environ[key] = value


def _load_catalog_state():
    try:
        return load_catalog(CATALOG_PATH), None
    except (CatalogError, OSError, ValueError) as exc:
        return None, str(exc)


_load_dotenv()
CATALOG, CATALOG_ERROR = _load_catalog_state()

EXTENSION_ORIGIN = r"chrome-extension://[a-p]{32}"

app = FastAPI(title="CardOptimizer", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=EXTENSION_ORIGIN,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def local_requests(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    origin = request.headers.get("origin")
    if origin is not None and re.fullmatch(EXTENSION_ORIGIN, origin) is None:
        return _error(request, 403, "origin_forbidden", "This API accepts requests from the Chrome extension.")
    if request.method == "POST":
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type != "application/json":
            return _error(request, 415, "json_required", "Send an application/json request.")
    return await call_next(request)


def _request_id(request: Request) -> str:
    return request.state.request_id


def _error(request: Request, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"code": code, "message": message, "request_id": _request_id(request)},
    )


def _catalog_down(request: Request) -> JSONResponse:
    return _error(request, 503, "catalog_unavailable", "Catalog is not available")


def _parse_amount(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError("amount must be a decimal")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("amount must be a decimal") from None
    if not amount.is_finite() or amount < 0:
        raise ValueError("amount must be positive, or 0 if explicitly sent")
    return amount


def _parse_category(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    category = str(value).strip().lower()
    if category not in CATEGORIES:
        raise ValueError(
            "category must be one of: " + ", ".join(sorted(CATEGORIES))
        )
    return category


def _parse_currency(value: Any) -> str:
    if value is None or str(value).strip() == "":
        return ""
    currency = str(value).strip().upper()
    if currency != "USD":
        raise ValueError("currency must be USD or empty")
    return currency


def _soft_category(value: Any) -> str | None:
    try:
        return _parse_category(value)
    except ValueError:
        return None


class EvidenceIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    merchant_hint: str | None = None
    item_hint: str | None = None
    category_hint: str | None = None
    amount: Any = None
    currency: str | None = None

    @field_validator("amount")
    @classmethod
    def amount_ok(cls, value: Any) -> Decimal | None:
        return _parse_amount(value)

    @field_validator("category_hint")
    @classmethod
    def category_ok(cls, value: Any) -> str | None:
        return _parse_category(value)

    @field_validator("currency")
    @classmethod
    def currency_ok(cls, value: Any) -> str:
        return _parse_currency(value)


class OverridesIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    merchant: str | None = None
    category: str | None = None
    amount: Any = None
    currency: str | None = None

    @field_validator("amount")
    @classmethod
    def amount_ok(cls, value: Any) -> Decimal | None:
        return _parse_amount(value)

    @field_validator("category")
    @classmethod
    def category_ok(cls, value: Any) -> str | None:
        return _parse_category(value)

    @field_validator("currency")
    @classmethod
    def currency_ok(cls, value: Any) -> str:
        return _parse_currency(value)


class RecommendationIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    client_run_id: str = Field(min_length=1)
    evidence: EvidenceIn = Field(default_factory=EvidenceIn)
    overrides: OverridesIn = Field(default_factory=OverridesIn)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _money(amount: Decimal | None) -> str | None:
    if amount is None:
        return None
    return format(amount, "f")


def _json_ready(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value


def _sources(catalog, evaluations: list[dict]) -> list[dict]:
    by_id = {}
    for card in catalog.ordered_cards():
        for source in card.sources:
            by_id.setdefault(source.id, source)
    ordered: list[str] = []
    for row in evaluations:
        for source_id in row.get("source_ids") or []:
            if source_id not in ordered:
                ordered.append(source_id)
    found = []
    for source_id in ordered:
        source = by_id.get(source_id)
        if source is not None:
            found.append({"id": source.id, "url": source.url, "title": source.title})
    return found


def _context_body(
    *,
    merchant: str,
    item: str,
    category: str | None,
    amount: Decimal | None,
    as_of: date,
) -> dict:
    return {
        "merchant": merchant,
        "item": item,
        "category": category,
        "channel": "online",
        "amount_usd": _money(amount),
        "as_of": as_of.isoformat(),
    }


def _decision_cards(catalog, evaluations: list[dict]) -> list[dict]:
    by_card = {row["card_id"]: row for row in evaluations}
    cards = []
    for card in catalog.ordered_cards():
        row = by_card[card.id]
        rule_ids = {condition.removeprefix("applied ") for condition in row["conditions"]}
        rules = [rule for rule in card.rules if rule.id in rule_ids]
        cards.append({
            "id": card.id,
            "name": card.product_name,
            "purchase_value_usd": float(row["immediate_value_usd"]),
            "ongoing_reward_percent": float(Decimal(row["recurring_rate"]) * 100),
            "rules": [
                rule.id if rule.cap is None else f"{rule.id} (cap: ${rule.cap.amount_usd} {rule.cap.cadence})"
                for rule in rules
            ],
        })
    return cards


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    issues = []
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", []) if part != "body"]
        issues.append({
            "field": ".".join(loc) or "body",
            "message": err.get("msg", "invalid"),
        })
    return JSONResponse(
        status_code=422,
        content={
            "code": "validation_error",
            "message": "Request validation failed",
            "request_id": _request_id(request),
            "field_issues": issues,
        },
    )


@app.get("/v1/health")
def health() -> dict:
    ollama = health_check()
    ready = CATALOG is not None
    status = "ok" if ready and ollama["available"] and ollama["vision_available"] else "degraded"
    return {
        "status": status,
        "catalog": {
            "ready": ready,
            "count": len(CATALOG.ordered_cards()) if ready else 0,
            "version": CATALOG.version if ready else None,
        },
        "ollama": ollama,
    }


@app.get("/v1/cards")
def cards(request: Request):
    if CATALOG is None:
        return _catalog_down(request)
    return {
        "catalog_version": CATALOG.version,
        "cards": [
            {"id": card.id, "issuer": card.issuer, "product_name": card.product_name}
            for card in CATALOG.ordered_cards()
        ],
    }


MAX_IMAGE_BASE64 = 12_000_000

_CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}


class VisionIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    image_base64: str = Field(min_length=16)


def _clean_vision_amount(value: Any) -> Any:
    if isinstance(value, str):
        cleaned = value.replace(",", "").replace(" ", "")
        for mark in _CURRENCY_SYMBOLS:
            cleaned = cleaned.replace(mark, "")
        return cleaned.strip("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
    return value


def _vision_currency(value: Any) -> str:
    raw = _text(value)
    if not raw:
        return ""
    mapped = _CURRENCY_SYMBOLS.get(raw, raw).upper()
    if len(mapped) == 3 and mapped.isalpha():
        return mapped
    return ""


@app.post("/v1/extract")
def extract(body: VisionIn, request: Request):
    data = body.image_base64.strip()
    if data.startswith("data:") and "," in data:
        data = data.split(",", 1)[1]
    if len(data) > MAX_IMAGE_BASE64:
        return JSONResponse(
            status_code=413,
            content={
                "code": "image_too_large",
                "message": "Screenshot is too large",
                "request_id": _request_id(request),
            },
        )
    try:
        guessed = interpret_image(data)
    except OllamaError as exc:
        return _error(request, 503, "vision_unavailable", str(exc))
    if not isinstance(guessed, dict) or not guessed:
        return {
            "status": "no_result",
            "fields": {},
            "request_id": _request_id(request),
        }
    fields: dict[str, str] = {}
    try:
        amount = _parse_amount(_clean_vision_amount(guessed.get("amount")))
    except ValueError:
        amount = None
    if amount is not None:
        fields["amount"] = _money(amount)
    merchant = _text(guessed.get("merchant"))
    if merchant:
        fields["merchant"] = merchant[:200]
    item = _text(guessed.get("item"))
    if item:
        fields["item"] = item[:200]
    category = _soft_category(guessed.get("category"))
    if category:
        fields["category"] = category
    currency = _vision_currency(guessed.get("currency"))
    if currency:
        fields["currency"] = currency
    return {
        "status": "ok" if fields else "no_result",
        "fields": fields,
        "request_id": _request_id(request),
    }


@app.post("/v1/recommendations")
def recommendations(body: RecommendationIn, request: Request):
    if CATALOG is None:
        return _catalog_down(request)

    evidence = body.evidence
    overrides = body.overrides
    merchant = _text(overrides.merchant) or _text(evidence.merchant_hint)
    item = _text(evidence.item_hint)
    category = overrides.category or evidence.category_hint
    amount = overrides.amount if overrides.amount is not None else evidence.amount
    currency = overrides.currency or evidence.currency
    if currency != "USD":
        amount = None
    as_of = date.today()
    normalized = _context_body(
        merchant=merchant,
        item=item,
        category=category,
        amount=amount,
        as_of=as_of,
    )
    missing = []
    if not category:
        missing.append("category")
    if amount is None:
        missing.append("amount_usd")
    if missing:
        return {
            "status": "needs_input",
            "missing_fields": missing,
            "normalized_context": normalized,
            "message": "Provide a category and an amount in USD to compare the cards.",
            "request_id": _request_id(request),
            "client_run_id": body.client_run_id,
        }

    context = AnalysisContext(
        merchant=merchant,
        domain="",
        item=item,
        category=category,
        channel="online",
        amount_usd=amount,
        as_of=as_of,
    )
    evaluations = evaluate_cards(CATALOG, context)
    try:
        picks = choose_cards(_decision_cards(CATALOG, evaluations), normalized)
    except OllamaError as exc:
        return _error(request, 503, "model_unavailable", str(exc))
    if picks is None:
        return _error(request, 503, "model_unavailable", "Qwen did not return two distinct cards. Try again.")

    by_card = {row["card_id"]: row for row in evaluations}
    recommendations = [
        recommendation_for(
            objective,
            by_card[picks[objective]["card_id"]],
            picks[objective]["reason"],
        )
        for objective in ("instant_savings", "long_term_usage")
    ]
    return {
        "request_id": _request_id(request),
        "client_run_id": body.client_run_id,
        "status": "ok",
        "normalized_context": normalized,
        "catalog_version": CATALOG.version,
        "recommendations": _json_ready(recommendations),
        "evaluations": evaluations,
        "sources": _sources(CATALOG, evaluations),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765)
