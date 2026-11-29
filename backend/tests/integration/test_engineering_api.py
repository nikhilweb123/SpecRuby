"""Process plans, feasibility, tool/gauge requirements, quality plans and VA/VE through the API."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration
API = "/api/v1"
SINCE = str(date.today() - timedelta(days=30))


def machine(s, name, ops, tol, ra, rate, **kw):
    m = s.post(
        f"{API}/machines",
        json={
            "name": name,
            "machine_type": "x",
            "operations": ops,
            "achievable_tolerance_mm": tol,
            "achievable_ra_um": ra,
            **kw,
        },
    ).json()
    s.post(
        f"{API}/machines/{m['id']}/rates",
        json={"hourly_rate": rate, "labour_rate_per_hour": "150", "effective_from": SINCE},
    )
    return m


def entered(s, rfq_id, **body):
    r = s.post(f"{API}/rfqs/{rfq_id}/characteristics", json=body)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def shop(register):
    """A shaft RFQ with engineer-entered drawing values, a lathe, a grinder and a saw."""
    s = register()
    rfq = make_rfq(s, make_customer(s)["id"], part_family="shaft", quantities=[1000])
    lathe = machine(s, "LT-1", ["turning", "facing", "boring", "milling"], "0.01", "0.8", "650", max_diameter_mm="300")
    grinder = machine(s, "CG-1", ["cylindrical_grinding"], "0.003", "0.2", "900", max_diameter_mm="200")
    saw = machine(s, "BS-1", ["sawing"], "0.5", "25", "250", max_diameter_mm="330")
    entered(
        s,
        rfq["id"],
        characteristic_type="diameter",
        label="Journal",
        nominal_value="35",
        unit="mm",
        upper_tol="0.018",
        lower_tol="0.002",
        is_critical=True,
    )
    entered(
        s, rfq["id"], characteristic_type="surface_finish", label="Journal finish", nominal_value="0.4", unit="µm Ra"
    )
    entered(s, rfq["id"], characteristic_type="material", label="Material", text_value="20MnCr5")
    return s, rfq, {"lathe": lathe, "grinder": grinder, "saw": saw}


def fill_times(s, plan, machines, tool=None):
    ops = []
    for o in plan["operations"]:
        o = {**o}
        if o["operation_type"] in ("sawing", "turning", "milling", "cylindrical_grinding"):
            o["setup_minutes"], o["cycle_minutes"] = "30", "5"
            if tool and o["operation_type"] == "turning":
                o["tools"] = [{"tool_id": tool["id"], "name": tool["name"]}]
        ops.append(o)
    r = s.put(f"{API}/process-plans/{plan['id']}", json={"operations": ops, "notes": ""})
    assert r.status_code == 200, r.text
    return r.json()


def test_plan_generation_editing_and_approval(shop, invite_member):
    s, rfq, m = shop
    plan = s.post(f"{API}/rfqs/{rfq['id']}/process-plans/generate").json()
    types = [o["operation_type"] for o in plan["operations"]]
    assert types == ["sawing", "turning", "turning", "milling", "cylindrical_grinding", "deburring", "inspection"]
    grind = plan["operations"][4]
    assert grind["machine_id"] == m["grinder"]["id"] and grind["cycle_minutes"] is None  # times never invented
    assert s.post(f"{API}/rfqs/{rfq['id']}/process-plans/generate").status_code == 409  # one draft at a time

    blocked = s.post(f"{API}/process-plans/{plan['id']}/approve", json={})
    assert blocked.status_code == 409 and "10: enter the setup time" in blocked.json()["error"]["details"]["problems"]
    estimator = invite_member(s, "estimator")
    assert estimator.post(f"{API}/process-plans/{plan['id']}/approve", json={}).status_code == 403

    plan = fill_times(s, plan, m)
    dup = s.put(f"{API}/process-plans/{plan['id']}", json={"operations": plan["operations"][:1] * 2})
    assert dup.status_code == 422
    approved = s.post(f"{API}/process-plans/{plan['id']}/approve", json={"note": "ok"}).json()
    assert approved["status"] == "approved" and approved["approved_by_name"] == "Owner Person"
    assert s.put(f"{API}/process-plans/{plan['id']}", json={"operations": []}).status_code == 409  # locked

    v2 = s.post(f"{API}/process-plans/{plan['id']}/revise").json()
    assert v2["version"] == 2 and v2["status"] == "draft" and len(v2["operations"]) == 7
    s.post(f"{API}/process-plans/{v2['id']}/approve", json={})
    statuses = {p["version"]: p["status"] for p in s.get(f"{API}/rfqs/{rfq['id']}/process-plans").json()}
    assert statuses == {1: "superseded", 2: "approved"}


def test_feasibility_uses_confirmed_values_and_needs_engineer_approval(shop, invite_member):
    s, rfq, m = shop
    assert s.post(f"{API}/rfqs/{rfq['id']}/feasibility").status_code == 409  # no plan
    plan = fill_times(s, s.post(f"{API}/rfqs/{rfq['id']}/process-plans/generate").json(), m)
    # a pending (unreviewed) reading must not count
    report = s.post(f"{API}/rfqs/{rfq['id']}/feasibility").json()
    assert report["verdict"] == "feasible" and report["is_current"]
    tol = next(i for i in report["items"] if i["check"] == "Tightest tolerance")
    assert tol["result"] == "ok" and tol["machines"] == ["CG-1"]
    assert report["requirements"]["tightest_band_mm"]["source"] == "Journal"
    assert any("draft plan v1" in r["message"] for r in report["risks"])
    assert len(report["characteristic_ids"]) == 3 and report["machines"][0]["name"]

    # Grinder becomes unavailable → not feasible; approving that needs a note
    s.put(
        f"{API}/machines/{m['grinder']['id']}",
        json={
            **{
                k: m["grinder"][k]
                for k in (
                    "name",
                    "machine_type",
                    "operations",
                    "achievable_tolerance_mm",
                    "achievable_ra_um",
                    "max_diameter_mm",
                )
            },
            "is_available": False,
        },
    )
    bad = s.post(f"{API}/rfqs/{rfq['id']}/feasibility").json()
    assert bad["verdict"] == "not_feasible" and bad["version"] == 2
    estimator = invite_member(s, "estimator")
    assert estimator.post(f"{API}/feasibility/{bad['id']}/approve", json={}).status_code == 403
    assert s.post(f"{API}/feasibility/{bad['id']}/approve", json={}).status_code == 422
    assert s.post(f"{API}/feasibility/{bad['id']}/approve", json={"note": "Outsource grinding"}).status_code == 200
    # first report was superseded by the re-run
    assert s.post(f"{API}/feasibility/{report['id']}/approve", json={}).status_code == 409

    # plan revised → the approved report is stale
    s.post(f"{API}/process-plans/{plan['id']}/approve", json={})
    reports = s.get(f"{API}/rfqs/{rfq['id']}/feasibility").json()
    assert reports[0]["is_current"] is True  # same plan id, now approved
    s.post(f"{API}/process-plans/{plan['id']}/revise")
    assert s.get(f"{API}/rfqs/{rfq['id']}/feasibility").json()[0]["is_current"] is False


def test_resources_gauges_and_quality_plan(shop):
    s, rfq, m = shop
    tool = s.post(
        f"{API}/tools", json={"name": "CNMG insert", "unit_cost": "450", "parts_per_tool": 60, "in_stock": False}
    ).json()
    s.post(f"{API}/gauges", json={"name": "Snap 35k6", "gauge_type": "snap", "size": "Ø35 k6"})
    plan = fill_times(s, s.post(f"{API}/rfqs/{rfq['id']}/process-plans/generate").json(), m, tool)
    res = s.get(f"{API}/process-plans/{plan['id']}/resources").json()
    tools = {t["name"]: t["status"] for t in res["tools"]}
    assert tools["CNMG insert"] == "not_in_stock" and tools["Cutting tool for 10 sawing"] == "missing"
    gauges = {g["name"]: g["status"] for g in res["gauges"]}
    # the journal has written limits but no fit code → micrometer, not the snap gauge
    assert gauges == {"Micrometer (0.001 mm)": "not_in_master", "Surface roughness tester": "not_in_master"}

    q = s.post(f"{API}/rfqs/{rfq['id']}/quality-plans/generate").json()
    rows = {i["characteristic"]: i for i in q["items"]}
    assert rows["Journal"]["specification"] == "Ø35 mm (+0.018 / +0.002)"
    assert rows["Journal"]["is_critical"] and rows["Journal finish"]["gauge"] == "Surface roughness tester"
    assert rows["Material"]["stage"] == "incoming"
    items = [
        *q["items"],
        {
            "characteristic": "Runout",
            "specification": "0.02 TIR",
            "method": "Dial on V-blocks",
            "gauge": "Dial indicator",
            "sample_size": "1",
            "frequency": "1 per shift",
            "stage": "final",
        },
    ]
    edited = s.put(f"{API}/quality-plans/{q['id']}", json={"items": items}).json()
    assert len(edited["items"]) == 4 and edited["items"][-1]["source"] == "user_entered"
    assert s.post(f"{API}/quality-plans/{q['id']}/approve", json={}).json()["status"] == "approved"
    assert s.put(f"{API}/quality-plans/{q['id']}", json={"items": items}).status_code == 409


def test_vave_savings_equal_two_engine_runs_and_decisions(shop):
    s, rfq, m = shop
    material = s.post(
        f"{API}/materials",
        json={"grade": "20MnCr5", "category": "Case-hardening steel", "form": "bar", "density_kg_m3": "7850"},
    ).json()
    s.post(
        f"{API}/materials/{material['id']}/rates",
        json={"rate_per_kg": "96", "scrap_rate_per_kg": "28", "effective_from": SINCE},
    )
    fill_times(s, s.post(f"{API}/rfqs/{rfq['id']}/process-plans/generate").json(), m)
    ops = [
        {"description": "Turn", "machine_id": m["lathe"]["id"], "setup_minutes": "60", "cycle_minutes": "14"},
        {"description": "Grind", "machine_id": m["grinder"]["id"], "setup_minutes": "30", "cycle_minutes": "9"},
    ]
    body = {
        "quantities": [1000],
        "material": {
            "material_id": material["id"],
            "gross_weight_kg": "4.2",
            "net_weight_kg": "2.9",
            "wastage_pct": "0",
        },
        "operations": ops,
        "rejection_pct": "2",
        "overhead_pct": "12",
        "profit_pct": "15",
    }
    est = s.post(f"{API}/rfqs/{rfq['id']}/estimates", json=body).json()
    [p] = s.post(f"{API}/rfqs/{rfq['id']}/vave/generate").json()
    assert p["rule"] == "relax_for_grinding" and p["estimate_version"] == 1 and p["quantified"]
    without = s.post(f"{API}/rfqs/{rfq['id']}/estimates/preview", json={**body, "operations": ops[:1]}).json()
    base = est["result"]["results"][0]["price_per_piece"]
    new = without["result"]["results"][0]["price_per_piece"]
    assert p["savings"][0] == {**p["savings"][0], "base_price": base, "new_price": new}
    assert Decimal(p["savings"][0]["saving"]) == Decimal(base) - Decimal(new)
    assert s.post(f"{API}/vave/{p['id']}/decide", json={"decision": "rejected"}).status_code == 422
    decided = s.post(f"{API}/vave/{p['id']}/decide", json={"decision": "accepted", "note": "Ask customer"}).json()
    assert decided["status"] == "accepted" and decided["decided_by_name"] == "Owner Person"
    assert s.post(f"{API}/vave/{p['id']}/decide", json={"decision": "rejected", "note": "x"}).status_code == 409
    assert s.post(f"{API}/rfqs/{rfq['id']}/vave/generate").json() == []  # already decided for this estimate
    assert len(s.get(f"{API}/rfqs/{rfq['id']}/vave").json()) == 1


def test_rfq_approval_needs_plan_and_feasibility(shop):
    s, rfq, m = shop
    material = s.post(f"{API}/materials", json={"grade": "S", "form": "bar", "density_kg_m3": "7850"}).json()
    s.post(
        f"{API}/materials/{material['id']}/rates",
        json={"rate_per_kg": "90", "scrap_rate_per_kg": "30", "effective_from": SINCE},
    )
    body = {
        "quantities": [1000],
        "material": {"material_id": material["id"], "gross_weight_kg": "1", "wastage_pct": "0"},
        "operations": [
            {"description": "Turn", "machine_id": m["lathe"]["id"], "setup_minutes": "1", "cycle_minutes": "1"}
        ],
        "rejection_pct": "0",
        "overhead_pct": "0",
        "profit_pct": "0",
    }
    est = s.post(f"{API}/rfqs/{rfq['id']}/estimates", json=body).json()
    s.post(f"{API}/estimates/{est['id']}/approve")
    for to in ("in_analysis", "in_review", "costed"):
        assert s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": to}).status_code == 200

    def approve_rfq():
        return s.post(f"{API}/rfqs/{rfq['id']}/status", json={"to_status": "approved"})

    assert "process plan" in approve_rfq().json()["error"]["message"]
    plan = fill_times(s, s.post(f"{API}/rfqs/{rfq['id']}/process-plans/generate").json(), m)
    s.post(f"{API}/process-plans/{plan['id']}/approve", json={})
    assert "feasibility" in approve_rfq().json()["error"]["message"]
    report = s.post(f"{API}/rfqs/{rfq['id']}/feasibility").json()
    s.post(f"{API}/feasibility/{report['id']}/approve", json={})
    assert approve_rfq().status_code == 200


def test_approval_never_covers_inputs_that_changed_after_the_check(shop):
    s, rfq, m = shop
    plan = fill_times(s, s.post(f"{API}/rfqs/{rfq['id']}/process-plans/generate").json(), m)

    def check():
        return s.post(f"{API}/rfqs/{rfq['id']}/feasibility").json()

    def approve(report):
        return s.post(f"{API}/feasibility/{report['id']}/approve", json={"note": "n"})

    def latest():
        return s.get(f"{API}/rfqs/{rfq['id']}/feasibility").json()[0]

    # approved against a draft plan, which is then edited: the report must not survive
    approved = check()
    assert approve(approved).status_code == 200
    ops = [o for o in plan["operations"] if o["operation_type"] != "cylindrical_grinding"]
    assert s.put(f"{API}/process-plans/{plan['id']}", json={"operations": ops}).status_code == 200
    assert latest()["status"] == "superseded"

    # a new drawing value after the check
    report = check()
    q = s.post(f"{API}/rfqs/{rfq['id']}/quality-plans/generate").json()
    journal = next(
        c for c in s.get(f"{API}/rfqs/{rfq['id']}/analysis").json()["characteristics"] if c["label"] == "Journal"
    )
    fixed = {k: journal[k] for k in ("characteristic_type", "label", "nominal_value", "unit", "is_critical")}
    r = s.patch(f"{API}/characteristics/{journal['id']}", json={**fixed, "upper_tol": "0.05", "lower_tol": "-0.05"})
    assert r.status_code == 200, r.text
    assert latest()["is_current"] is False
    assert approve(report).json()["error"]["code"] == "STALE"
    # ... and the quality plan still listing the rejected value can't be approved either
    assert s.post(f"{API}/quality-plans/{q['id']}/approve", json={}).json()["error"]["code"] == "STALE"

    # a machine capability change after the check
    report = check()
    lathe = m["lathe"]
    keep = ("name", "machine_type", "operations", "achievable_ra_um", "max_diameter_mm")
    s.put(f"{API}/machines/{lathe['id']}", json={**{k: lathe[k] for k in keep}, "achievable_tolerance_mm": "0.5"})
    assert approve(report).json()["error"]["code"] == "STALE"
    assert approve(check()).status_code == 200
