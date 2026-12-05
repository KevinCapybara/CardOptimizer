"""Load the static five-card catalog."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from backend.app.models import Catalog, CatalogError, CatalogFile


def load_catalog(path: Path) -> Catalog:
    if not path.is_file():
        raise CatalogError(f"Catalog file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        parsed = CatalogFile.model_validate(raw)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise CatalogError(f"Catalog is invalid: {exc}") from exc

    if len(parsed.cards) != 5:
        raise CatalogError(
            f"Catalog must contain exactly 5 cards, found {len(parsed.cards)}"
        )
    ids = [card.id for card in parsed.cards]
    if len(set(ids)) != 5:
        raise CatalogError("Catalog card ids must be unique")

    ordered = sorted(parsed.cards, key=lambda card: card.id)
    return Catalog(
        version=parsed.catalog_version,
        cards={card.id: card for card in ordered},
    )
