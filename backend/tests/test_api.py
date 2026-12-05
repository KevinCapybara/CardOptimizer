"""HTTP API tests for CardOptimizer."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, base_url="http://127.0.0.1:8765")


def test_health_returns_json():
    response = client.get("/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert set(body["catalog"]) == {"ready", "count", "version"}
    assert set(body["ollama"]) == {"available", "model", "vision_available", "vision_model"}


def test_cards_from_chrome_without_a_token():
    origin = "chrome-extension://" + "a" * 32
    response = client.get("/v1/cards", headers={"Origin": origin})
    assert response.status_code == 200
    assert len(response.json()["cards"]) == 5
    assert response.headers["Access-Control-Allow-Origin"] == origin


def test_amount_abc_is_422():
    response = client.post(
        "/v1/recommendations",
        json={
            "client_run_id": "bad-amount",
            "overrides": {"category": "dining", "amount": "abc"},
        },
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"]
    assert body["message"]
    assert body["request_id"]
    assert isinstance(body["field_issues"], list) and body["field_issues"]


def test_dining_override_recommends(monkeypatch):
    import app.main as main_module

    monkeypatch.setattr(
        main_module,
        "choose_cards",
        lambda cards, context: {
            "instant_savings": {
                "card_id": "chase_freedom_unlimited",
                "reason": "3% back on dining.",
            },
            "long_term_usage": {
                "card_id": "chase_sapphire_preferred",
                "reason": "3x points on dining.",
            },
        },
    )
    response = client.post(
        "/v1/recommendations",
        json={
            "client_run_id": "dining-100",
            "overrides": {"category": "dining", "amount": 100, "currency": "USD"},
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["client_run_id"] == "dining-100"
    assert len(body["recommendations"]) == 2
    assert len(body["evaluations"]) == 5
    assert body["recommendations"][0]["objective"] == "instant_savings"
    assert body["recommendations"][1]["objective"] == "long_term_usage"
    assert body["recommendations"][0]["card_id"] == "chase_freedom_unlimited"
    assert body["recommendations"][0]["reason"] == "3% back on dining."
    assert body["recommendations"][1]["card_id"] == "chase_sapphire_preferred"


def test_model_choice_drives_selection(monkeypatch):
    import app.main as main_module

    def choose(cards, context):
        assert len(cards) == 5
        assert all(card["rules"] and card["purchase_value_usd"] for card in cards)
        assert context["merchant"] == "Local Cafe"
        assert context["item"] == "Lunch catering"
        assert context["category"] == "dining"
        assert context["amount_usd"] == "100"
        assert set(context) == {"merchant", "item", "category", "amount_usd", "channel", "as_of"}
        return {
            "instant_savings": {
                "card_id": "chase_sapphire_preferred",
                "reason": "Model prefers points here.",
            },
            "long_term_usage": {
                "card_id": "wells_fargo_active_cash",
                "reason": "Flat 2% on everything.",
            },
        }

    monkeypatch.setattr(main_module, "choose_cards", choose)
    response = client.post(
        "/v1/recommendations",
        json={
            "client_run_id": "model-pick",
            "evidence": {
                "item_hint": "Lunch catering",
                "merchant_hint": "Local Cafe",
                "category_hint": "dining",
                "amount": "100",
                "currency": "USD",
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    instant, long_term = body["recommendations"]
    assert instant["card_id"] == "chase_sapphire_preferred"
    assert instant["reason"] == "Model prefers points here."
    assert long_term["card_id"] == "wells_fargo_active_cash"
    assert long_term["reason"] == "Flat 2% on everything."
    evaluation_ids = {row["id"] for row in body["evaluations"]}
    assert instant["evaluation_id"] in evaluation_ids
    assert long_term["evaluation_id"] in evaluation_ids


def test_model_unavailable_returns_503(monkeypatch):
    import app.main as main_module

    monkeypatch.setattr(main_module, "choose_cards", lambda cards, context: None)
    response = client.post(
        "/v1/recommendations",
        json={
            "client_run_id": "model-down",
            "overrides": {"category": "dining", "amount": 100, "currency": "USD"},
        },
    )
    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "model_unavailable"
    assert body["message"]
    assert body["request_id"]


def test_extract_rejects_website_origins():
    response = client.post(
        "/v1/extract",
        headers={"Origin": "https://example.org"},
        json={"image_base64": "a" * 32},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "origin_forbidden"


def test_extract_maps_vision_fields(monkeypatch):
    import app.main as main_module

    monkeypatch.setattr(
        main_module,
        "interpret_image",
        lambda data: {
            "amount": "1,299.99",
            "currency": "usd",
            "merchant": "Demo Shop",
            "item": "Jacket",
            "category": "general_retail",
        },
    )
    response = client.post(
        "/v1/extract",
        json={"image_base64": "a" * 32, "mime": "image/jpeg"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["fields"]["amount"] == "1299.99"
    assert body["fields"]["currency"] == "USD"
    assert body["fields"]["category"] == "general_retail"


def test_extract_no_vision_result(monkeypatch):
    import app.main as main_module

    monkeypatch.setattr(
        main_module, "interpret_image", lambda data: None
    )
    response = client.post(
        "/v1/extract",
        json={"image_base64": "a" * 32},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "no_result"
