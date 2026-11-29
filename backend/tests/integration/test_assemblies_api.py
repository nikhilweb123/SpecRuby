"""Assembly BOMs: costing from known costs and linked estimates, versions, approval, import and limits."""

import io

import pytest
from openpyxl import Workbook

from tests.integration.commercial_helpers import API, approved_estimate, machine, ok
from tests.integration.conftest import make_customer, make_rfq

pytestmark = pytest.mark.integration


@pytest.fixture
def shop(register):
    s = register()
    rfq = make_rfq(s, make_customer(s)["id"], quantities=[100, 500])
    m = machine(s)
    return s, rfq, m, approved_estimate(s, rfq["id"], m, [100, 500])


def row(key, name, quantity=1, cost=None, parent=None, **extra):
    base = {"key": key, "parent_key": parent, "part_name": name, "quantity": quantity, "known_unit_cost": cost}
    return {**base, **extra}


def linked(key, name, estimate, quantity=1, at=500, parent=None):
    return row(key, name, quantity, None, parent, cost_source="estimate", estimate_id=estimate, estimate_quantity=at)


def body(items, **over):
    base = {
        "assembly_number": "ASM-1",
        "name": "Pump unit",
        "items": items,
        "overhead_pct": "10",
        "profit_pct": "20",
        "operations": [{"description": "Fit", "minutes": "30", "rate_per_hour": "400"}],
    }
    return {**base, **over}


def create(s, items, **over):
    return ok(s.post(f"{API}/assemblies", json=body(items, **over)), 201)


def test_costs_roll_up_from_known_costs_and_linked_estimates(shop):
    s, _, _, estimate = shop
    cost_at_500 = next(r for r in estimate["result"]["results"] if r["quantity"] == 500)["cost_per_piece"]
    assert cost_at_500 == "260.15"  # the cost, not the 312.18 selling price
    asm = create(
        s,
        [row("s", "Rotor sub", 2), linked("a", "Shaft", estimate["id"], 1, parent="s"), row("b", "Seal", 4, "12.50")],
    )
    preview = ok(s.post(f"{API}/assemblies/{asm['id']}/estimates/preview", json={"build_quantity": 10}))
    result = preview["result"]
    # sub = 260.15; × 2 = 520.30; seals 50.00; fit 30 min × 400/h = 200.00 → 770.30; +10% = 847.33; +20% = 1016.80
    assert (result["parts_cost"], result["direct_cost"]) == ("570.30", "770.30")
    assert (result["cost_per_assembly"], result["price_per_assembly"]) == ("847.33", "1016.80")
    assert result["batch_price"] == "10168.00"
    sources = {i["key"]: i["source"] for i in preview["inputs"]["items"]}
    assert "estimate v1 at 500 pcs" in sources["a"] and sources["s"] == "Sum of child rows"
    assert ok(s.get(f"{API}/assemblies/{asm['id']}/estimates")) == []


def test_missing_costs_block_and_are_listed(shop):
    s, _, _, estimate = shop
    asm = create(
        s,
        [
            row("1", "Housing", 1, "500"),
            row("2", "Cover", 2),
            row("3", "Pin", 4, cost_source="estimate"),
        ],
    )
    r = s.post(f"{API}/assemblies/{asm['id']}/estimates", json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "MISSING_CHILD_COSTS"
    assert r.json()["error"]["details"]["parts"] == ["Cover", "Pin"]
    no_pct = create(s, [row("1", "A", 1, "1")], assembly_number="ASM-2", overhead_pct=None, profit_pct=None)
    r = s.post(f"{API}/assemblies/{no_pct['id']}/estimates", json={})
    assert r.json()["error"]["details"]["missing"] == ["overhead_pct", "profit_pct"]
    unchosen = create(s, [linked("1", "Shaft", estimate["id"], at=None)], assembly_number="ASM-3")
    r = s.post(f"{API}/assemblies/{unchosen['id']}/estimates", json={})
    assert r.json()["error"]["code"] == "MISSING_CHILD_COSTS"


def test_fifty_child_parts_cost_correctly_and_fifty_one_are_refused(shop):
    s, _, _, _ = shop
    items = [row(str(i), f"Part {i}", 2, "1.15") for i in range(50)]
    asm = create(s, items, operations=[], overhead_pct="0", profit_pct="0")
    saved = ok(s.post(f"{API}/assemblies/{asm['id']}/estimates", json={}), 201)
    assert saved["result"]["cost_per_assembly"] == "115.00" and len(saved["result"]["lines"]) == 50
    too_many = body([*items, row("x", "51st", 1, "1")], assembly_number="ASM-51")
    assert s.post(f"{API}/assemblies", json=too_many).status_code == 422


def test_bom_structure_is_validated_on_save(shop):
    s = shop[0]
    for items in (
        [row("1", "A", 1, "1"), row("1", "B", 1, "1")],
        [row("1", "A", parent="2"), row("2", "B", parent="1")],
        [row("1", "A", 1, "1", parent="zz")],
        [row("1", "Sub", 1, "9"), row("2", "Child", 1, "1", parent="1")],
    ):
        r = s.post(f"{API}/assemblies", json=body(items))
        assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_BOM", r.text
    create(s, [])
    assert s.post(f"{API}/assemblies", json=body([])).json()["error"]["code"] == "NUMBER_TAKEN"


def test_versions_approval_staleness_and_edit_conflicts(shop, invite_member):
    s, rfq, m, estimate = shop
    engineer, estimator = invite_member(s, "engineer"), invite_member(s, "estimator")
    asm = create(estimator, [linked("a", "Shaft", estimate["id"])])
    v1 = ok(estimator.post(f"{API}/assemblies/{asm['id']}/estimates", json={}), 201)
    assert estimator.post(f"{API}/assembly-estimates/{v1['id']}/approve").status_code == 403
    assert ok(engineer.post(f"{API}/assembly-estimates/{v1['id']}/approve"))["status"] == "approved"
    assert s.delete(f"{API}/assemblies/{asm['id']}").json()["error"]["code"] == "HAS_APPROVED_ESTIMATE"

    changed = {**body([linked("a", "Shaft", estimate["id"], 2)]), "edit_version": asm["edit_version"]}
    ok(s.put(f"{API}/assemblies/{asm['id']}", json=changed))
    assert s.put(f"{API}/assemblies/{asm['id']}", json=changed).json()["error"]["code"] == "EDIT_CONFLICT"
    v2 = ok(s.post(f"{API}/assemblies/{asm['id']}/estimates", json={}), 201)
    assert v2["version"] == 2 and v2["result"]["parts_cost"] != v1["result"]["parts_cost"]

    # The linked estimate is replaced: the saved v2 can't be approved and nothing new is calculated from it.
    approved_estimate(s, rfq["id"], m, [100, 500], profit_pct="30")
    for response in (
        engineer.post(f"{API}/assembly-estimates/{v2['id']}/approve"),
        s.post(f"{API}/assemblies/{asm['id']}/estimates", json={}),
    ):
        assert response.status_code == 409 and response.json()["error"]["code"] == "STALE", response.text
    history = {e["version"]: e for e in ok(s.get(f"{API}/assemblies/{asm['id']}/estimates"))}
    assert history[1]["status"] == "approved" and history[1]["result"] == v1["result"]  # history never changes

    audit = ok(s.get(f"{API}/audit", params={"entity_type": "assembly", "entity_id": asm["id"]}))
    assert [a["action"] for a in reversed(audit)] == ["create", "estimate", "approve", "update", "estimate"]


def workbook(rows):
    book = Workbook()
    book.active.append(["ref", "parent_ref", "part_name", "part_number", "quantity", "unit_cost", "cost_note"])
    for r in rows:
        book.active.append(r)
    buffer = io.BytesIO()
    book.save(buffer)
    return {"file": ("bom.xlsx", buffer.getvalue(), "application/octet-stream")}


def test_excel_import_is_all_or_nothing(shop, invite_member):
    s = shop[0]
    asm = create(s, [row("old", "Old row", 1, "1")])
    bad = s.post(
        f"{API}/assemblies/{asm['id']}/import",
        files=workbook([[1, None, "Good", "", 1, 5], [2, 9, "Orphan", "", 1, 5]]),
    )
    assert bad.status_code == 422
    assert ok(s.get(f"{API}/assemblies/{asm['id']}"))["items"][0]["part_name"] == "Old row"
    done = ok(
        s.post(
            f"{API}/assemblies/{asm['id']}/import",
            files=workbook([[1, None, "Sub", "", 2], [2, 1, "Pin", "P-9", 3, 4.25, "quote 7"]]),
        )
    )
    assert [i["part_name"] for i in done["items"]] == ["Sub", "Pin"] and done["edit_version"] == 2
    result = ok(s.post(f"{API}/assemblies/{asm['id']}/estimates/preview", json={}))["result"]
    assert result["parts_cost"] == "25.50"  # 3 × 4.25 = 12.75 per sub, × 2
    viewer = invite_member(s, "viewer")
    assert viewer.post(f"{API}/assemblies/{asm['id']}/import", files=workbook([])).status_code == 403
    assert s.get(f"{API}/assemblies/import-template").status_code == 200
