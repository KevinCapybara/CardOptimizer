"""CardOptimizer HTTP API. Loopback only."""

from __future__ import annotations

import os
import secrets
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.catalog import CatalogError, load_catalog
from app.models import AnalysisContext
from app.optimizer import recommend

try:
    from app.ollama import health_check, interpret
except Exception:
    def health_check() -> dict:
        return {"available": False, "model": ""}

    def interpret(evidence: dict) -> dict | None:
        return None


CATEGORIES = {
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
        if key and key not in os.environ:
            os.environ[key] = value


def _loopback_host() -> str:
    host = os.environ.get("CARD_OPTIMIZER_HOST", "127.0.0.1").strip() or "127.0.0.1"
    if host not in {"127.0.0.1", "localhost", "::1"}:
        return "127.0.0.1"
    return host


def _cors_origins() -> list[str]:
    origin = os.environ.get("CARD_OPTIMIZER_EXTENSION_ORIGIN", "").strip()
    if origin:
        return [origin]
    return ["http://127.0.0.1:8765"]


def _load_catalog_state():
    try:
        return load_catalog(CATALOG_PATH), None
    except (CatalogError, OSError, ValueError) as exc:
        return None, str(exc)


_load_dotenv()
CATALOG, CATALOG_ERROR = _load_catalog_state()

app = FastAPI(title="CardOptimizer", docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    return await call_next(request)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid.uuid4())


def _unauthorized(request: Request) -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={
            "code": "unauthorized",
            "message": "Missing or invalid bearer token",
            "request_id": _request_id(request),
        },
    )


def _catalog_down(request: Request) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "code": "catalog_unavailable",
            "message": "Catalog is not available",
            "request_id": _request_id(request),
        },
    )


def _authorized(request: Request) -> bool:
    expected = os.environ.get("CARD_OPTIMIZER_TOKEN", "").strip()
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    provided = token.strip()
    if scheme.lower() != "bearer" or not expected or not provided:
        return False
    return secrets.compare_digest(provided, expected)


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


def _soft_amount(value: Any) -> Decimal | None:
    try:
        return _parse_amount(value)
    except ValueError:
        return None


def _soft_category(value: Any) -> str | None:
    try:
        return _parse_category(value)
    except ValueError:
        return None


class EvidenceIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    page_url: str | None = None
    hostname: str | None = None
    title: str | None = None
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
    if value is None:
        return ""
    return str(value).strip()


def _strip_page_url(url: str | None) -> str:
    raw = _text(url)
    if not raw:
        return ""
    parts = urlsplit(raw)
    if not parts.scheme and not parts.netloc:
        return raw.split("#", 1)[0].split("?", 1)[0]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _domain(hostname: str | None, page_url: str) -> str:
    raw = _text(hostname) or page_url
    if not raw:
        return ""
    candidate = raw if "://" in raw else "https://" + raw
    host = urlsplit(candidate).hostname or ""
    if host.startswith("www."):
        host = host[4:]
    return host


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
    domain: str,
    item: str,
    category: str | None,
    amount: Decimal | None,
    as_of: date,
) -> dict:
    return {
        "merchant": merchant,
        "domain": domain,
        "item": item,
        "category": category,
        "channel": "online",
        "amount_usd": _money(amount),
        "as_of": as_of.isoformat(),
    }


def _ollama_health() -> dict:
    try:
        result = health_check()
    except Exception:
        return {"available": False, "model": ""}
    if not isinstance(result, dict):
        return {"available": False, "model": ""}
    return {
        "available": bool(result.get("available")),
        "model": str(result.get("model") or ""),
    }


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
    ollama = _ollama_health()
    ready = CATALOG is not None
    status = "ok" if ready and ollama["available"] else "degraded"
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
    if not _authorized(request):
        return _unauthorized(request)
    if CATALOG is None:
        return _catalog_down(request)
    return {
        "catalog_version": CATALOG.version,
        "cards": [
            {"id": card.id, "issuer": card.issuer, "product_name": card.product_name}
            for card in CATALOG.ordered_cards()
        ],
    }


@app.post("/v1/recommendations")
def recommendations(body: RecommendationIn, request: Request):
    if not _authorized(request):
        return _unauthorized(request)
    if CATALOG is None:
        return _catalog_down(request)

    evidence = body.evidence
    overrides = body.overrides
    page_url = _strip_page_url(evidence.page_url)
    merchant = _text(overrides.merchant) or _text(evidence.merchant_hint)
    item = _text(evidence.item_hint)
    category = overrides.category or evidence.category_hint
    amount = overrides.amount if overrides.amount is not None else evidence.amount
    currency = overrides.currency or evidence.currency
    warnings: list[str] = []

    needs_fill = not category or not merchant or not item or amount is None
    if needs_fill:
        guessed = None
        try:
            guessed = interpret(
                {
                    "page_url": page_url,
                    "hostname": evidence.hostname or "",
                    "title": evidence.title or "",
                    "merchant_hint": evidence.merchant_hint or "",
                    "item_hint": evidence.item_hint or "",
                    "category_hint": evidence.category_hint or "",
                    "amount": _money(evidence.amount),
                    "currency": evidence.currency or "",
                }
            )
        except Exception:
            guessed = None
            warnings.append("Local model was unavailable.")
        if guessed is None and "Local model was unavailable." not in warnings:
            warnings.append("Local model returned no context.")
        elif isinstance(guessed, dict):
            if not category:
                category = _soft_category(guessed.get("category"))
            if not merchant:
                merchant = _text(guessed.get("merchant"))
            if not item:
                item = _text(guessed.get("item"))
            if amount is None and _parse_currency_soft(guessed.get("currency")):
                amount = _soft_amount(guessed.get("amount"))

    page_known = bool(
        _text(evidence.hostname) or _text(evidence.title) or _text(evidence.merchant_hint)
    )
    if not category and page_known:
        category = "online_retail"

    as_of = date.today()
    domain = _domain(evidence.hostname, page_url)
    normalized = _context_body(
        merchant=merchant,
        domain=domain,
        item=item,
        category=category,
        amount=amount,
        as_of=as_of,
    )
    if not category:
        return {
            "status": "needs_input",
            "missing_fields": ["category"],
            "normalized_context": normalized,
            "message": "Category is required before a card can be recommended.",
            "request_id": _request_id(request),
            "client_run_id": body.client_run_id,
        }

    context = AnalysisContext(
        merchant=merchant,
        domain=domain,
        item=item,
        category=category,
        channel="online",
        amount_usd=amount,
        as_of=as_of,
    )
    result = recommend(CATALOG, context).model_dump()
    evaluations = _json_ready(result["evaluations"])
    if amount is None:
        warnings.append("Amount was not provided; rankings use the earn rate.")
    return {
        "request_id": _request_id(request),
        "client_run_id": body.client_run_id,
        "status": "ok",
        "normalized_context": normalized,
        "catalog_version": CATALOG.version,
        "recommendations": _json_ready(result["recommendations"]),
        "evaluations": evaluations,
        "sources": _sources(CATALOG, evaluations),
        "warnings": warnings,
    }


def _parse_currency_soft(value: Any) -> bool:
    try:
        _parse_currency(value)
    except ValueError:
        return False
    return True


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("CARD_OPTIMIZER_PORT", "8765"))
    uvicorn.run(app, host=_loopback_host(), port=port)
