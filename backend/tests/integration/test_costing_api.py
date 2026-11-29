from datetime import date, timedelta

import pytest

from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration
API = "/api/v1"
TODAY = date.today()


def masters(s):
    machine = s.post(
        f"{API}/machines",
        json={
            "name": "LT-1 CNC Lathe",
            "machine_type": "CNC turning centre",
            "achievable_tolerance_mm": "0.01",
            "achievable_ra_um": "0.8",
            "operations": ["turning", "boring"],
            "max_diameter_mm": "300",
        },
    ).json()
    s.post(
        f"{API}/machines/{machine['id']}/rates",
        json={"hourly_rate": "650", "labour_rate_per_hour": "150", "effective_from": str(TODAY - timedelta(days=30))},
    )
    material = s.post(f"{API}/materials", json={"grade": "EN8 (080M40)", "form": "bar", "density_kg_m3": "7850"}).json()
    s.post(
        f"{API}/materials/{material['id']}/rates",
        json={"rate_per_kg": "78", "scrap_rate_per_kg": "28", "effective_from": str(TODAY - timedelta(days=30))},
    )
    process = s.post(f"{API}/secondary-processes", json={"name": "Zinc plating", "rate_basis": "per_kg"}).json()
    s.post(
        f"{API}/secondary-processes/{process['id']}/rates",
        json={"rate": "18", "minimum_charge": "2500", "effective_from": str(TODAY)},
    )
    tool = s.post(f"{API}/tools", json={"name": "CNMG 120408 insert", "unit_cost": "450", "parts_per_tool": 60}).json()
    return machine, material, process, tool


def request(machine, material, process, tool, **over):
    body = {
        "quantities": [500],
        "material": {
            "material_id": material["id"],
            "gross_weight_kg": "2.85",
            "net_weight_kg": "1.10",
            "wastage_pct": "2",
        },
        "operations": [
            {"description": "Turning op 1", "machine_id": machine["id"], "setup_minutes": "45", "cycle_minutes": "7.5"}
        ],
        "tooling": [{"tool_id": tool["id"]}],
        "secondary": [{"process_id": process["id"], "weight_kg": "1.10"}],
        "rejection_pct": "2",
        "overhead_pct": "12",
        "profit_pct": "15",
    }
    body.update(over)
    return body


@pytest.fixture
def setup(register):
    s = register()
    rfq = make_rfq(s, make_customer(s)["id"], quantities=[500])
    return s, rfq, masters(s)


def test_masters_and_versioned_rates(setup):
    s, _, (machine, material, _, _) = setup
    listed = s.get(f"{API}/machines").json()
    assert listed[0]["current_rate"]["hourly_rate"] == "650.00"
    future = s.post(
        f"{API}/machines/{machine['id']}/rates",
        json={"hourly_rate": "700", "labour_rate_per_hour": "160", "effective_from": str(TODAY + timedelta(days=10))},
    )
    assert future.status_code == 201
    assert s.get(f"{API}/machines").json()[0]["current_rate"]["hourly_rate"] == "650.00"  # future rate not yet active
    history = s.get(f"{API}/machines/{machine['id']}/rates").json()
    assert [h["hourly_rate"] for h in history] == ["700.00", "650.00"]
    dup = s.post(
        f"{API}/materials/{material['id']}/rates",
        json={"rate_per_kg": "80", "scrap_rate_per_kg": "30", "effective_from": str(TODAY - timedelta(days=30))},
    )
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "RATE_DATE_TAKEN"
    bad = s.post(
        f"{API}/machines",
        json={
            "name": "X",
            "machine_type": "Y",
            "achievable_tolerance_mm": "-1",
            "achievable_ra_um": "1",
            "operations": ["turning"],
        },
    )
    assert bad.status_code == 422


def test_preview_resolves_master_rates_and_records_sources(setup):
    s, rfq, (machine, material, process, tool) = setup
    r = s.post(f"{API}/rfqs/{rfq['id']}/estimates/preview", json=request(machine, material, process, tool))
    assert r.status_code == 200, r.text
    inputs, result = r.json()["inputs"], r.json()["result"]
    q = result["results"][0]
    lines = {ln["description"]: ln["amount"] for ln in q["lines"]}
    # hand-check: material 2.85×1.02×78=226.75; scrap −49.00; machine 81.25; labour 18.75; setup 45/60×800/500=1.20;
    # tool 450/60=7.50; plating 1.10×18=19.80 → direct 306.25; rejection 6.13; overhead 37.49; cost 349.87;
    # profit 52.48; price 402.35
    assert (
        lines["Raw material: EN8 (080M40) bar"] == "226.75" and lines["Scrap credit (chips/offcuts sold)"] == "-49.00"
    )
    assert lines["Turning op 1: setup"] == "1.20" and lines["Tooling: CNMG 120408 insert"] == "7.50"
    assert q["direct_cost"] == "306.25" and q["cost_per_piece"] == "349.87" and q["price_per_piece"] == "402.35"
    assert inputs["sources"]["material.rate_per_kg"].startswith("Material master · EN8 (080M40) bar")
    assert inputs["sources"]["operations[0].machine_rate_per_hour"].startswith("Machine master · LT-1")
    assert inputs["material"]["rate_per_kg"] == "78.00" and inputs["rate_ids"]["material"]


def test_overrides_org_defaults_and_missing_inputs(setup):
    s, rfq, (machine, material, process, tool) = setup
    body = request(machine, material, process, tool)
    body["operations"][0]["machine_rate_per_hour"] = "700"
    inputs = s.post(f"{API}/rfqs/{rfq['id']}/estimates/preview", json=body).json()["inputs"]
    assert inputs["sources"]["operations[0].machine_rate_per_hour"] == "Override"
    assert inputs["operations"][0]["machine_rate_per_hour"] == "700"

    no_pct = request(machine, material, process, tool, rejection_pct=None, overhead_pct=None, profit_pct=None)
    missing = s.post(f"{API}/rfqs/{rfq['id']}/estimates/preview", json=no_pct)
    assert missing.status_code == 422 and set(missing.json()["error"]["details"]["missing"]) == {
        "rejection_pct",
        "overhead_pct",
        "profit_pct",
    }
    s.patch(
        f"{API}/organization",
        json={
            "settings": {
                "gst_pct": "18",
                "default_rejection_pct": "2",
                "default_overhead_pct": "12",
                "default_margin_pct": "15",
                "default_wastage_pct": "2",
            }
        },
    )
    ok = s.post(f"{API}/rfqs/{rfq['id']}/estimates/preview", json=no_pct).json()
    assert ok["inputs"]["sources"]["overhead_pct"] == "Organisation settings"
    assert ok["result"]["results"][0]["price_per_piece"] == "402.35"

    blank_cycle = request(machine, material, process, tool)
    blank_cycle["operations"][0]["cycle_minutes"] = None
    r = s.post(f"{API}/rfqs/{rfq['id']}/estimates/preview", json=blank_cycle)
    assert r.status_code == 422 and r.json()["error"]["details"]["missing"] == ["operations[0].cycle_minutes"]


def test_versions_snapshots_approval_and_compare(setup, invite_member):
    s, rfq, (machine, material, process, tool) = setup
    v1 = s.post(f"{API}/rfqs/{rfq['id']}/estimates", json=request(machine, material, process, tool)).json()
    assert v1["version"] == 1 and v1["status"] == "draft" and v1["created_by_name"] == "Owner Person"
    # A rate change after saving never alters the saved estimate
    s.post(
        f"{API}/materials/{material['id']}/rates",
        json={"rate_per_kg": "90", "scrap_rate_per_kg": "28", "effective_from": str(TODAY)},
    )
    again = s.get(f"{API}/estimates/{v1['id']}").json()
    assert again["result"]["results"][0]["price_per_piece"] == "402.35"
    v2 = s.post(f"{API}/rfqs/{rfq['id']}/estimates", json=request(machine, material, process, tool)).json()
    assert v2["version"] == 2 and v2["inputs"]["material"]["rate_per_kg"] == "90.00"
    assert v2["result"]["results"][0]["price_per_piece"] != "402.35"

    diff = s.get(f"{API}/estimates/compare", params={"a": v1["id"], "b": v2["id"]}).json()
    changes = {c["description"]: c for c in diff["by_quantity"][0]["changes"]}
    assert changes["Raw material: EN8 (080M40) bar"]["a"] == "226.75"
    assert changes["Raw material: EN8 (080M40) bar"]["b"] == "261.63"  # 2.85 × 1.02 × 90 = 261.63

    estimator = invite_member(s, "estimator")
    assert estimator.post(f"{API}/estimates/{v1['id']}/approve").status_code == 403
    assert s.post(f"{API}/estimates/{v1['id']}/approve").json()["status"] == "approved"
    assert s.post(f"{API}/estimates/{v2['id']}/approve").json()["approved_by_name"] == "Owner Person"
    statuses = {e["version"]: e["status"] for e in s.get(f"{API}/rfqs/{rfq['id']}/estimates").json()}
    assert statuses == {1: "superseded", 2: "approved"}
    assert s.post(f"{API}/estimates/{v1['id']}/approve").status_code == 409
    assert any(a["action"] == "approve" and a["entity_type"] == "estimate" for a in s.get(f"{API}/audit").json())


def test_price_breaks(setup):
    s, rfq, (machine, material, process, tool) = setup
    result = s.post(
        f"{API}/rfqs/{rfq['id']}/estimates/preview",
        json=request(machine, material, process, tool, quantities=[100, 500]),
    ).json()["result"]
    small, big = result["results"]
    assert (small["quantity"], big["quantity"]) == (100, 500)
    assert float(small["price_per_piece"]) > float(big["price_per_piece"])  # setup + plating minimum spread wider


def test_rfq_status_requires_estimates(setup):
    s, rfq, (machine, material, process, tool) = setup
    for to in ("in_analysis", "in_review"):
        s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": to})
    blocked = s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "costed"})
    assert blocked.status_code == 409 and "Save a cost estimate" in blocked.json()["error"]["message"]
    est = s.post(f"{API}/rfqs/{rfq['id']}/estimates", json=request(machine, material, process, tool)).json()
    assert s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "costed"}).status_code == 200
    assert s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "approved"}).status_code == 409
    s.post(f"{API}/estimates/{est['id']}/approve")
    after = s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "approved"})  # now needs the plan too
    assert after.status_code == 409 and "process plan" in after.json()["error"]["message"]


def test_permissions_and_soft_delete(setup, invite_member):
    s, _, (machine, _, _, tool) = setup
    estimator = invite_member(s, "estimator")
    assert estimator.get(f"{API}/machines").status_code == 200
    assert estimator.post(f"{API}/tools", json={"name": "x", "unit_cost": "1", "parts_per_tool": 1}).status_code == 403
    assert (
        estimator.post(
            f"{API}/machines/{machine['id']}/rates",
            json={"hourly_rate": "1", "labour_rate_per_hour": "1", "effective_from": str(TODAY)},
        ).status_code
        == 403
    )
    assert s.delete(f"{API}/tools/{tool['id']}").status_code == 204
    assert all(t["id"] != tool["id"] for t in s.get(f"{API}/tools").json())
