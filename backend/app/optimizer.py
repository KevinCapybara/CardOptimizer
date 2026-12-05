"""Deterministic card scoring. No model calls."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from backend.app.models import AnalysisContext, Card, Catalog, RecommendationResult, Rule

MONEY = Decimal("0.01")
RATE = Decimal("0.0001")


def recommend(catalog: Catalog, context: AnalysisContext) -> RecommendationResult:
    evaluations = [
        _evaluate(card, context) for card in catalog.ordered_cards()
    ]
    instant = _pick(evaluations, "instant")
    long_term = _pick(
        [row for row in evaluations if row["card_id"] != instant["card_id"]],
        "long_term",
    )
    for row in evaluations:
        row.pop("_instant_key", None)
        row.pop("_long_term_key", None)

    recommendations = [
        _recommendation("instant_savings", instant),
        _recommendation("long_term_usage", long_term),
    ]
    return RecommendationResult(
        recommendations=recommendations,
        evaluations=evaluations,
    )


def _evaluate(card: Card, context: AnalysisContext) -> dict:
    applied_earn: list[Rule] = []
    applied_credit: list[Rule] = []
    excluded: list[str] = []
    earn_by_group: dict[str, tuple[Decimal, Rule]] = {}
    credit_by_group: dict[str, tuple[Decimal, Rule]] = {}

    for rule in card.rules:
        reason = _mismatch(rule, context)
        if reason is not None:
            excluded.append(f"{rule.id}: {reason}")
            continue
        if rule.kind == "earn":
            rate = _earn_usd_per_usd(rule, card)
            current = earn_by_group.get(rule.stacking_group)
            if current is None or rate > current[0]:
                if current is not None:
                    excluded.append(
                        f"{current[1].id}: lower rate in stacking group {rule.stacking_group}"
                    )
                earn_by_group[rule.stacking_group] = (rate, rule)
            else:
                excluded.append(
                    f"{rule.id}: lower rate in stacking group {rule.stacking_group}"
                )
        else:
            amount = _bounded_credit(rule, context.amount_usd)
            current = credit_by_group.get(rule.stacking_group)
            if current is None or amount > current[0]:
                if current is not None:
                    excluded.append(
                        f"{current[1].id}: lower credit in stacking group {rule.stacking_group}"
                    )
                credit_by_group[rule.stacking_group] = (amount, rule)
            else:
                excluded.append(
                    f"{rule.id}: lower credit in stacking group {rule.stacking_group}"
                )

    applied_earn = [rule for _, rule in earn_by_group.values()]
    applied_credit = [rule for _, rule in credit_by_group.values()]
    earn_rate = sum((rate for rate, _ in earn_by_group.values()), Decimal("0"))
    credit_total = sum((amount for amount, _ in credit_by_group.values()), Decimal("0"))
    if context.amount_usd is not None:
        credit_total = min(credit_total, context.amount_usd)

    immediate: Decimal | None
    if context.amount_usd is None:
        immediate = None
        credit_display = None
    else:
        immediate = context.amount_usd * earn_rate + credit_total
        credit_display = _money(credit_total)

    applied = applied_earn + applied_credit
    rule_ids = [rule.id for rule in applied] or ["none"]
    source_ids: list[str] = []
    for rule in applied:
        for source_id in rule.source_ids:
            if source_id not in source_ids:
                source_ids.append(source_id)

    conditions = [f"applied {rule.id}" for rule in applied]
    if context.amount_usd is not None and credit_total > 0:
        conditions.append(f"credit bounded to {_money(credit_total)}")

    return {
        "id": f"eval-{card.id}",
        "card_id": card.id,
        "product_name": card.product_name,
        "issuer": card.issuer,
        "effective_earn_rate": _rate(earn_rate),
        "immediate_value_usd": None if immediate is None else _money(immediate),
        "eligible_credit_usd": credit_display,
        "recurring_rate": _rate(earn_rate),
        "conditions": conditions,
        "excluded": excluded,
        "reason": _card_reason(card, rule_ids, immediate, earn_rate),
        "source_ids": source_ids,
        "terms_url": card.sources[0].url if card.sources else None,
        "_instant_key": immediate if immediate is not None else earn_rate,
        "_long_term_key": earn_rate,
    }


def _recommendation(objective: str, row: dict) -> dict:
    return {
        "objective": objective,
        "card_id": row["card_id"],
        "product_name": row["product_name"],
        "issuer": row["issuer"],
        "headline": _headline(objective, row),
        "reason": row["reason"],
        "evaluation_id": row["id"],
    }


def _headline(objective: str, row: dict) -> str:
    if objective == "instant_savings":
        if row["immediate_value_usd"] is None:
            return f"{row['effective_earn_rate']} earn rate"
        return f"${row['immediate_value_usd']} immediate value"
    if row["immediate_value_usd"] is None:
        return f"{row['recurring_rate']} recurring earn rate"
    return f"${row['immediate_value_usd']} recurring value"


def _card_reason(
    card: Card,
    rule_ids: list[str],
    immediate: Decimal | None,
    earn_rate: Decimal,
) -> str:
    rules = ", ".join(rule_ids)
    if immediate is None:
        return (
            f"{card.product_name} earn rate {_rate(earn_rate)} from {rules}. "
            "Dollar amount unavailable."
        )
    return (
        f"{card.product_name} value ${_money(immediate)} "
        f"at earn rate {_rate(earn_rate)} from {rules}."
    )


def _pick(rows: list[dict], kind: str) -> dict:
    key_name = "_instant_key" if kind == "instant" else "_long_term_key"

    def sort_key(row: dict) -> tuple:
        return (-row[key_name], row["card_id"])

    return sorted(rows, key=sort_key)[0]


def _mismatch(rule: Rule, context: AnalysisContext) -> str | None:
    if rule.activation_required:
        return "activation required"
    if rule.enrollment_required:
        return "enrollment required"
    if rule.categories and context.category not in rule.categories:
        return "category mismatch"
    if rule.merchants:
        merchant = context.merchant.casefold()
        if not any(name.casefold() in merchant for name in rule.merchants):
            return "merchant mismatch"
    if rule.channel != "any" and rule.channel != context.channel:
        return "channel mismatch"
    period = rule.effective_period
    if period.start is not None and context.as_of < period.start:
        return "outside effective period"
    if period.end is not None and context.as_of > period.end:
        return "outside effective period"
    return None


def _earn_usd_per_usd(rule: Rule, card: Card) -> Decimal:
    rate = rule.reward_rate
    assert rate is not None
    if rate.unit == "usd_per_usd":
        return rate.value
    return rate.value * card.point_value_usd


def _bounded_credit(rule: Rule, amount: Decimal | None) -> Decimal:
    assert rule.credit_amount_usd is not None
    credit = rule.credit_amount_usd
    if rule.cap is not None:
        credit = min(credit, rule.cap.amount_usd)
    if amount is None:
        return credit
    return min(credit, amount)


def _money(value: Decimal) -> str:
    return format(value.quantize(MONEY, rounding=ROUND_HALF_UP), "f")


def _rate(value: Decimal) -> str:
    return format(value.quantize(RATE, rounding=ROUND_HALF_UP), "f")
