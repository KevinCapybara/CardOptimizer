"""HTTP API tests for CardOptimizer."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["CARD_OPTIMIZER_TOKEN"] = "test-token"

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_json():
    response = client.get("/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert set(body["catalog"]) == {"ready", "count", "version"}
    assert set(body["ollama"]) == {"available", "model"}


def test_cards_without_token_are_401():
    response = client.get("/v1/cards")
    assert response.status_code == 401
    body = response.json()
    assert body["code"]
    assert body["message"]
    assert body["request_id"]


def test_amount_abc_is_422():
    response = client.post(
        "/v1/recommendations",
        headers={"Authorization": "Bearer test-token"},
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


def test_dining_override_recommends():
    response = client.post(
        "/v1/recommendations",
        headers={"Authorization": "Bearer test-token"},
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
