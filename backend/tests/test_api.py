from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["service"] == "SpecRuby"


def test_create_rfq_and_calculate_cost():
    created = client.post("/api/rfqs", json={
        "customer_name": "Test Customer",
        "part_name": "Flange",
        "part_number": "FL-100",
        "quantity": 10,
        "material": "EN8",
    })
    assert created.status_code == 201
    rfq_id = created.json()["id"]

    cost = client.post(f"/api/rfqs/{rfq_id}/cost", json={
        "material_rate": 100,
        "weight_kg": 2,
        "machine_rate": 500,
        "machine_hours": 1,
        "setup_hours": 0.5,
        "secondary_cost": 50,
        "overhead_percent": 10,
        "profit_percent": 15,
    })
    assert cost.status_code == 200
    assert cost.json()["total_cost"] == 1265.0


def test_missing_rfq_returns_not_found():
    response = client.get("/api/rfqs/999999")
    assert response.status_code == 404


def test_assembly_cost():
    response = client.post("/api/assemblies/cost", json={
        "parts": [
            {"part_name": "Housing", "quantity": 1, "known_cost": 500},
            {"part_name": "Cover", "quantity": 2, "known_cost": 100},
        ]
    })
    assert response.status_code == 200
    assert response.json()["assembly_cost"] == 700.0
