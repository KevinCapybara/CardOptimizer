"""Catalog and scoring models for CardOptimizer."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class CatalogError(Exception):
    """Raised when the static catalog is missing or invalid."""


class RewardRate(BaseModel):
    unit: Literal["usd_per_usd", "points_per_usd"]
    value: Decimal


class Cap(BaseModel):
    amount_usd: Decimal
    cadence: str


class EffectivePeriod(BaseModel):
    start: date | None = None
    end: date | None = None


class Source(BaseModel):
    id: str
    url: str
    title: str
    section: str
    accessed_on: date
    effective_on: date | None = None
    status: str


class Rule(BaseModel):
    id: str
    kind: Literal["earn", "credit"]
    reward_rate: RewardRate | None = None
    credit_amount_usd: Decimal | None = None
    categories: list[str] = Field(default_factory=list)
    merchants: list[str] = Field(default_factory=list)
    channel: Literal["any", "online", "in_store"]
    exclusions: list[str] = Field(default_factory=list)
    cap: Cap | None = None
    activation_required: bool
    enrollment_required: bool
    stacking_group: str
    effective_period: EffectivePeriod
    source_ids: list[str]
    demo_assumption: str | None = None

    @model_validator(mode="after")
    def kind_has_amount(self) -> "Rule":
        if self.kind == "earn" and self.reward_rate is None:
            raise ValueError(f"earn rule {self.id} requires reward_rate")
        if self.kind == "credit" and self.credit_amount_usd is None:
            raise ValueError(f"credit rule {self.id} requires credit_amount_usd")
        return self


class Card(BaseModel):
    id: str
    issuer: str
    product_name: str
    market: str
    reward_currency: str
    point_value_usd: Decimal
    sources: list[Source]
    rules: list[Rule]


class CatalogFile(BaseModel):
    catalog_version: str
    popularity_proxy: str = ""
    cards: list[Card]


class Catalog(BaseModel):
    version: str
    cards: dict[str, Card]

    def ordered_cards(self) -> list[Card]:
        return [self.cards[card_id] for card_id in self.cards]


class AnalysisContext(BaseModel):
    merchant: str
    domain: str
    item: str
    category: str | None
    channel: str = "online"
    amount_usd: Decimal | None
    as_of: date


class RecommendationResult(BaseModel):
    recommendations: list[dict]
    evaluations: list[dict]
