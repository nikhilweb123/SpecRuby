import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    """App whose auth dependency yields a signed-in estimator (no database needed for stateless maths)."""
    from app.main import create_app
    from app.modules.identity.deps import AuthContext, get_context

    app = create_app()
    user = SimpleNamespace(id=uuid.uuid4(), full_name="Test", is_platform_admin=False)
    app.dependency_overrides[get_context] = lambda: AuthContext(
        user=user, organization_id=uuid.uuid4(), role="estimator", ip=None, request_id=None
    )
    return TestClient(app)


BASE = {
    "material_rate_per_kg": "100",
    "gross_weight_kg": "2",
    "machine_rate_per_hour": "500",
    "cycle_time_hours": "1",
    "setup_time_hours": "0.5",
    "batch_quantity": 1,
    "secondary_cost_per_piece": "50",
    "overhead_pct": "10",
    "margin_pct": "15",
}


def test_piece_cost_matches_engine(client):
    response = client.post("/api/v1/calculations/piece-cost", json={**BASE, "batch_quantity": 50})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cost_per_piece"] == "830.50"
    assert body["price_per_piece"] == "955.08"
    assert body["batch_price"] == "47754.00"
    assert [line["category"] for line in body["lines"]][:3] == ["material", "machining", "setup"]


def test_json_numbers_do_not_introduce_float_error(client):
    response = client.post(
        "/api/v1/calculations/piece-cost", json={**BASE, "gross_weight_kg": 0.1, "material_rate_per_kg": 0.3}
    )
    assert response.status_code == 200
    assert response.json()["lines"][0]["amount"] == "0.03"


def test_piece_cost_lists_missing_inputs(client):
    response = client.post("/api/v1/calculations/piece-cost", json={"batch_quantity": 10})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "MISSING_INPUTS"
    assert "material_rate_per_kg" in error["details"]["missing"]


def test_negative_input_rejected(client):
    response = client.post("/api/v1/calculations/piece-cost", json={**BASE, "overhead_pct": "-5"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_assembly_cost(client):
    response = client.post(
        "/api/v1/calculations/assembly-cost",
        json={
            "items": [
                {"part_name": "Housing", "quantity": 1, "unit_cost": "500"},
                {"part_name": "Cover", "quantity": 2, "unit_cost": "100"},
            ]
        },
    )
    assert response.status_code == 200
    assert response.json()["total"] == "700.00"


def test_assembly_missing_cost_blocks_total(client):
    response = client.post(
        "/api/v1/calculations/assembly-cost",
        json={"items": [{"part_name": "Housing", "quantity": 1, "unit_cost": None}]},
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"]["parts"] == ["Housing"]


def test_quotation_totals(client):
    response = client.post(
        "/api/v1/calculations/quotation-totals",
        json={
            "lines": [
                {"description": "Flange", "quantity": 500, "unit_price": "412.50"},
                {"description": "Tooling", "quantity": 1, "unit_price": "18000"},
            ],
            "tax_pct": "18",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "line_totals": ["206250.00", "18000.00"],
        "subtotal": "224250.00",
        "tax_amount": "40365.00",
        "grand_total": "264615.00",
    }


def test_quotation_totals_reject_bad_tax(client):
    response = client.post(
        "/api/v1/calculations/quotation-totals",
        json={"lines": [{"description": "x", "quantity": 1, "unit_price": "1"}], "tax_pct": "150"},
    )
    assert response.status_code == 422
