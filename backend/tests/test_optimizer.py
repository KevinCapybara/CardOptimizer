"""Scoring checks against the fictional five-card fixture."""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.catalog import load_catalog
from backend.app.models import AnalysisContext, Catalog
from backend.app.optimizer import recommend

FIXTURE = Path(__file__).parent / "fixtures" / "mini_catalog.json"
AS_OF = date(2026, 12, 4)


def _catalog():
    return load_catalog(FIXTURE)


def _context(**overrides) -> AnalysisContext:
    fields = {
        "merchant": "General Store",
        "domain": "general.example",
        "item": "Widget",
        "category": "general_retail",
        "channel": "online",
        "amount_usd": Decimal("100"),
        "as_of": AS_OF,
    }
    fields.update(overrides)
    return AnalysisContext(**fields)


def _eval(result, card_id: str) -> dict:
    return next(row for row in result.evaluations if row["card_id"] == card_id)


def _winner(result, objective: str) -> dict:
    return next(row for row in result.recommendations if row["objective"] == objective)


def test_instant_credit_and_long_term_rate():
    result = recommend(_catalog(), _context())
    card_a = _eval(result, "card_a")
    card_b = _eval(result, "card_b")
    assert card_a["immediate_value_usd"] == "12.00"
    assert card_a["eligible_credit_usd"] == "10.00"
    assert card_a["effective_earn_rate"] == "0.0200"
    assert "a_base_2" in card_a["reason"]
    assert "a_credit_10" in card_a["reason"]
    assert card_b["immediate_value_usd"] == "5.00"
    assert card_b["recurring_rate"] == "0.0500"
    assert "b_base_5" in card_b["reason"]
    instant = _winner(result, "instant_savings")
    long_term = _winner(result, "long_term_usage")
    assert instant["card_id"] == "card_a"
    assert instant["headline"] == "$12.00 back"
    assert long_term["card_id"] == "card_c"
    assert long_term["headline"] == "3.00% rewards"


def test_same_card_would_win_both_reserves_instant():
    result = recommend(_catalog(), _context(category="dining"))
    instant = _winner(result, "instant_savings")
    long_term = _winner(result, "long_term_usage")
    assert instant["card_id"] == "card_b"
    assert _eval(result, "card_b")["immediate_value_usd"] == "25.00"
    assert long_term["card_id"] == "card_c"
    assert instant["card_id"] != long_term["card_id"]


def test_points_convert_with_labeled_point_value():
    result = recommend(_catalog(), _context())
    card_c = _eval(result, "card_c")
    assert card_c["effective_earn_rate"] == "0.0300"
    assert card_c["immediate_value_usd"] == "3.00"
    assert "c_base_3x" in card_c["reason"]


def test_credit_bounded_by_purchase_amount():
    result = recommend(_catalog(), _context(amount_usd=Decimal("4")))
    card_a = _eval(result, "card_a")
    assert card_a["eligible_credit_usd"] == "4.00"
    assert card_a["immediate_value_usd"] == "4.08"


def test_missing_amount_returns_two_cards_and_null_dollars():
    result = recommend(_catalog(), _context(amount_usd=None))
    assert len(result.recommendations) == 2
    ids = {row["card_id"] for row in result.recommendations}
    assert len(ids) == 2
    for row in result.evaluations:
        assert row["immediate_value_usd"] is None
    assert _winner(result, "instant_savings")["card_id"] == "card_b"
    assert _winner(result, "long_term_usage")["card_id"] != "card_b"


def test_ineligible_merchant_falls_back_to_base():
    result = recommend(_catalog(), _context(merchant="Target"))
    card_d = _eval(result, "card_d")
    assert card_d["effective_earn_rate"] == "0.0100"
    assert card_d["immediate_value_usd"] == "1.00"
    assert any("d_onlymart_8" in item for item in card_d["excluded"])
    assert "d_base_1" in card_d["reason"]


def test_expired_rate_ignored():
    result = recommend(_catalog(), _context())
    card_c = _eval(result, "card_c")
    assert card_c["effective_earn_rate"] == "0.0300"
    assert card_c["recurring_rate"] == "0.0300"
    assert any("c_expired_10x" in item for item in card_c["excluded"])


def test_same_stacking_group_does_not_add():
    result = recommend(_catalog(), _context(category="gas"))
    card_e = _eval(result, "card_e")
    assert card_e["effective_earn_rate"] == "0.0200"
    assert card_e["immediate_value_usd"] == "2.00"
    assert "e_gas_2" in card_e["reason"]
    assert "0.0350" not in card_e["effective_earn_rate"]


def test_two_recommendations_and_five_evaluations():
    result = recommend(_catalog(), _context())
    assert len(result.recommendations) == 2
    assert len(result.evaluations) == 5
    objectives = [row["objective"] for row in result.recommendations]
    assert objectives == ["instant_savings", "long_term_usage"]
    picked = [row["card_id"] for row in result.recommendations]
    assert len(set(picked)) == 2
    assert {row["card_id"] for row in result.evaluations} == {
        "card_a",
        "card_b",
        "card_c",
        "card_d",
        "card_e",
    }
    for row in result.recommendations:
        assert any(ev["id"] == row["evaluation_id"] for ev in result.evaluations)


REAL = ROOT / "backend" / "data" / "cards.json"


def _ids(result) -> tuple:
    return tuple(row["card_id"] for row in result.recommendations)


def test_empty_slot_when_a_pool_has_no_card():
    catalog = _catalog()
    cash_cards = {
        card.id: card
        for card in catalog.ordered_cards()
        if card.reward_currency == "cash_back"
    }
    points_cards = {
        card.id: card
        for card in catalog.ordered_cards()
        if card.reward_currency == "points"
    }
    cash_result = recommend(Catalog(version=catalog.version, cards=cash_cards), _context())
    points_result = recommend(
        Catalog(version=catalog.version, cards=points_cards), _context()
    )
    assert _winner(cash_result, "instant_savings")["card_id"] == "card_a"
    empty_long = _winner(cash_result, "long_term_usage")
    assert empty_long["card_id"] is None
    assert empty_long["reason"] == "No percentage rewards card qualifies for this spend."
    empty_instant = _winner(points_result, "instant_savings")
    assert empty_instant["card_id"] is None
    assert empty_instant["reason"] == "No cash-back card qualifies for this spend."
    assert _winner(points_result, "long_term_usage")["card_id"] == "card_c"


def test_spend_profiles_change_winners():
    catalog = load_catalog(REAL)
    by_id = {card.id: card for card in catalog.ordered_cards()}
    profiles = [
        _context(category="online_retail", merchant="Shop", amount_usd=Decimal("100")),
        _context(category="dining", merchant="Cafe", amount_usd=Decimal("80")),
        _context(category="grocery", merchant="Market", amount_usd=Decimal("120")),
        _context(category="grocery", merchant="Market", amount_usd=Decimal("40000")),
    ]
    results = [recommend(catalog, context) for context in profiles]
    pairs = [_ids(result) for result in results]
    assert len(set(pairs)) >= 3
    assert pairs[2] != pairs[3]
    for result in results:
        instant = _winner(result, "instant_savings")
        long_term = _winner(result, "long_term_usage")
        assert instant["card_id"] and long_term["card_id"]
        assert instant["card_id"] != long_term["card_id"]
        assert by_id[instant["card_id"]].reward_currency == "cash_back"
        assert instant["headline"].startswith("$")
        assert by_id[long_term["card_id"]].reward_currency != "cash_back"
        assert long_term["headline"].endswith("% rewards")
    assert _winner(results[0], "instant_savings")["card_id"] == "citi_double_cash"
    assert _winner(results[0], "long_term_usage")["headline"] == "1.00% rewards"
    assert _winner(results[1], "instant_savings")["card_id"] == "chase_freedom_unlimited"
    assert _winner(results[1], "long_term_usage")["headline"] == "3.00% rewards"
    assert _winner(results[2], "instant_savings")["card_id"] == "amex_blue_cash_preferred"
    assert _winner(results[3], "instant_savings")["card_id"] == "citi_double_cash"
