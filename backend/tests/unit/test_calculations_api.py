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
