"""Deterministic card scoring. No model calls."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from backend.app.models import AnalysisContext, Card, Catalog, RecommendationResult, Rule

MONEY = Decimal("0.01")
RATE = Decimal("0.0001")
# Points and miles are percentage rewards. Cash-back percent rates stay in the
# instant pool so the two slots are not ranked by the same dollar earn rate.
POINTS_CURRENCIES = {"points", "miles", "ultimate_rewards"}
NO_CASH_BACK = "No cash-back card qualifies for this spend."
NO_PERCENTAGE = "No percentage rewards card qualifies for this spend."


def recommend(catalog: Catalog, context: AnalysisContext) -> RecommendationResult:
    evaluations = [
        _evaluate(card, context) for card in catalog.ordered_cards()
    ]
    instant = _pick(
        [row for row in evaluations if row["_cash_back"]],
        "instant",
    )
    long_rows = [row for row in evaluations if row["_percentage"]]
    if instant is not None:
        long_rows = [row for row in long_rows if row["card_id"] != instant["card_id"]]
    long_term = _pick(long_rows, "long_term")
    recommendations = [
        _recommendation("instant_savings", instant, NO_CASH_BACK),
        _recommendation("long_term_usage", long_term, NO_PERCENTAGE),
    ]
    return RecommendationResult(
        recommendations=recommendations,
        evaluations=[_public_evaluation(row) for row in evaluations],
    )


def evaluate_cards(catalog: Catalog, context: AnalysisContext) -> list[dict]:
    return [_public_evaluation(_evaluate(card, context)) for card in catalog.ordered_cards()]


def _public_evaluation(row: dict) -> dict:
    return {key: value for key, value in row.items() if not key.startswith("_")}


def _evaluate(card: Card, context: AnalysisContext) -> dict:
    excluded: list[str] = []
    earn_matches: dict[str, list[tuple[Decimal, Rule]]] = {}
    credit_by_group: dict[str, tuple[Decimal, Rule]] = {}

    for rule in card.rules:
        reason = _mismatch(rule, context)
        if reason is not None:
            excluded.append(f"{rule.id}: {reason}")
            continue
        if rule.kind == "earn":
            rate = _earn_usd_per_usd(rule, card)
            earn_matches.setdefault(rule.stacking_group, []).append((rate, rule))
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

    applied_earn: list[Rule] = []
    earn_rate = Decimal("0")
    earn_dollars = Decimal("0")
    for rules in earn_matches.values():
        applied, group_excluded, headline, dollars = _apply_earn_group(
            rules, context.amount_usd
        )
        applied_earn.extend(applied)
        excluded.extend(group_excluded)
        earn_rate += headline
        earn_dollars += dollars
    applied_credit = [rule for _, rule in credit_by_group.values()]
    credit_total = sum((amount for amount, _ in credit_by_group.values()), Decimal("0"))
    if context.amount_usd is not None:
        credit_total = min(credit_total, context.amount_usd)

    immediate: Decimal | None
    if context.amount_usd is None:
        immediate = None
        credit_display = None
    else:
        # Instant dollars are this purchase only. A capped bonus covers spend up
        # to the cap; the rest earns the next rate in that stacking group.
        immediate = earn_dollars + credit_total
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
    if (
        context.amount_usd is not None
        and earn_dollars != context.amount_usd * earn_rate
    ):
        conditions.append("earn cap applied to this purchase")

    cash_back = _is_cash_back(card)
    percentage = _is_percentage(card)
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
        "_cash_back": cash_back,
        "_percentage": percentage,
        # Cash back: dollar value of this purchase. With no amount, the cash rate.
        "_instant_key": immediate if immediate is not None else earn_rate,
        # Long-term: category earn rate as a fraction of spend (3x at $0.01 = 3%).
        "_long_term_key": earn_rate,
    }


def recommendation_for(objective: str, row: dict, reason: str | None = None) -> dict:
    return {
        "objective": objective,
        "card_id": row["card_id"],
        "product_name": row["product_name"],
        "issuer": row["issuer"],
        "headline": _headline(objective, row),
        "reason": reason or row["reason"],
        "evaluation_id": row["id"],
    }


def _recommendation(objective: str, row: dict | None, empty_message: str) -> dict:
    if row is None:
        return {
            "objective": objective,
            "card_id": None,
            "product_name": None,
            "issuer": None,
            "headline": empty_message,
            "reason": empty_message,
            "evaluation_id": None,
        }
    return recommendation_for(objective, row)


def _headline(objective: str, row: dict) -> str:
    if objective == "instant_savings":
        if row["immediate_value_usd"] is None:
            return f"{_percent_text(row['effective_earn_rate'])} cash back"
        return f"${row['immediate_value_usd']} back"
    return f"{_percent_text(row['recurring_rate'])} rewards"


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


def _pick(rows: list[dict], kind: str) -> dict | None:
    if not rows:
        return None
    key_name = "_instant_key" if kind == "instant" else "_long_term_key"

    def sort_key(row: dict) -> tuple:
        return (-row[key_name], row["card_id"])

    return sorted(rows, key=sort_key)[0]


def _is_cash_back(card: Card) -> bool:
    # Cash-back pays dollars: explicit cash_back currency, or usd_per_usd
    # percent-back with a $1 point value. Points currencies are not cash back.
    if card.reward_currency in POINTS_CURRENCIES:
        return False
    if card.reward_currency == "cash_back":
        return True
    units = _earn_units(card)
    return units == {"usd_per_usd"} and card.point_value_usd == Decimal("1")


def _is_percentage(card: Card) -> bool:
    # Percentage structure is points/miles, or percent-back that is not cash.
    # Cash-back percent rates are scored only as instant dollars.
    if card.reward_currency in POINTS_CURRENCIES:
        return True
    units = _earn_units(card)
    if "points_per_usd" in units:
        return True
    return "usd_per_usd" in units and not _is_cash_back(card)


def _earn_units(card: Card) -> set[str]:
    units: set[str] = set()
    for rule in card.rules:
        if rule.kind == "earn" and rule.reward_rate is not None:
            units.add(rule.reward_rate.unit)
    return units


def _apply_earn_group(
    rules: list[tuple[Decimal, Rule]],
    amount: Decimal | None,
) -> tuple[list[Rule], list[str], Decimal, Decimal]:
    ordered = sorted(rules, key=lambda item: (-item[0], item[1].id))
    headline = ordered[0][0]
    applied: list[Rule] = []
    dollars = Decimal("0")
    if amount is None:
        applied.append(ordered[0][1])
    else:
        remaining = amount
        for rate, rule in ordered:
            if remaining <= 0:
                break
            room = remaining if rule.cap is None else min(remaining, rule.cap.amount_usd)
            if room <= 0:
                continue
            dollars += room * rate
            remaining -= room
            applied.append(rule)
            if rule.cap is None:
                break
    applied_ids = {rule.id for rule in applied}
    excluded = [
        f"{rule.id}: lower rate in stacking group {rule.stacking_group}"
        for _, rule in ordered
        if rule.id not in applied_ids
    ]
    return applied, excluded, headline, dollars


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


def _percent_text(rate_text: str) -> str:
    pct = (Decimal(rate_text) * Decimal("100")).quantize(MONEY, rounding=ROUND_HALF_UP)
    return format(pct, "f") + "%"
