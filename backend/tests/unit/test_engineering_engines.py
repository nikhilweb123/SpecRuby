"""Feasibility, planning, tool/gauge, quality and VA/VE engines (acceptance checks for phases 8-10)."""

from decimal import Decimal as D

import pytest

from engines.costing.estimate import calculate_estimate, from_snapshot
from engines.engineering import feasibility, planning, quality, resources, vave
from engines.engineering.common import Char, MachineCap, PlanOp, part_requirements


def machine(mid, name, ops, tol="0.01", ra="1.6", **kw):
    return MachineCap(mid, name, tuple(ops), kw.pop("available", True), D(tol), D(ra), **kw)


LATHE = machine("lt1", "LT-1 CNC Lathe", ["turning", "facing", "boring", "drilling"], ra="0.8", max_diameter_mm=D(300))
BAR = machine("lt2", "LT-2 Bar Lathe", ["turning", "boring"], max_diameter_mm=D(65))
VMC = machine(
    "vmc", "VMC-1", ["milling", "drilling", "tapping"], travel_x_mm=D(850), travel_y_mm=D(500), travel_z_mm=D(500)
)
GRINDER = machine("cg1", "CG-1 Grinder", ["cylindrical_grinding"], tol="0.003", ra="0.2", max_diameter_mm=D(200))
SAW = machine("bs1", "BS-1 Saw", ["sawing"], tol="0.5", ra="25", max_diameter_mm=D(330))
SHOP = [LATHE, BAR, VMC, GRINDER, SAW]


def char(cid, ctype, label, **kw):
    return Char(cid, ctype, label, **kw)


BORE_H7 = char("b", "diameter", "Bore", nominal_value="40", fit_code="H7", upper_tol="0.025", lower_tol="0")
OD = char("od", "diameter", "OD", nominal_value="114", upper_tol="0.1", lower_tol="-0.1")
RA16 = char("ra", "surface_finish", "Bore finish", nominal_value="1.6", unit="µm Ra")
JOURNAL = char("j", "diameter", "Journal", nominal_value="35", fit_code="k6", upper_tol="0.018", lower_tol="0.002")
RA04 = char("ra4", "surface_finish", "Journal finish", nominal_value="0.4")


def ops(*spec):
    return [PlanOp(seq, t, t, machine_id=m, is_outsourced=out) for seq, t, m, out in spec]


FLANGE_PLAN = ops((10, "sawing", "bs1", False), (20, "turning", "lt1", False), (30, "boring", "lt1", False))


# ── part requirements ───────────────────────────────────────────────────────
def test_requirements_trace_their_source():
    req = part_requirements([BORE_H7, OD, RA16, char("e", "envelope", "Overall size", nominal_value="120 × 80 × 60")])
    assert (req.tightest_band.value, req.tightest_band.source_label) == (D("0.025"), "Bore")
    assert req.max_diameter.value == D("114") and req.finest_ra.value == D("1.6")
    assert req.envelope == (D(120), D(80), D(60))


# ── feasibility ─────────────────────────────────────────────────────────────
def test_feasible_flange_with_reasons():
    r = feasibility.evaluate(FLANGE_PLAN, SHOP, [BORE_H7, OD, RA16])
    assert r.verdict == "feasible"
    tol = next(i for i in r.items if i.check == "Tightest tolerance")
    assert tol.result == "ok" and tol.machines == ["LT-1 CNC Lathe"]
    assert "needs capability ≤ 0.0125 mm" in tol.reason
    # 0.01 > 0.025/3 → thin margin is a risk, not a failure
    assert any("thin margin" in x.message for x in r.risks)


def test_envelope_fails_when_part_exceeds_every_machine():
    big = char("big", "diameter", "Flange OD", nominal_value="350")
    r = feasibility.evaluate(FLANGE_PLAN, SHOP, [big])
    assert r.verdict == "not_feasible"
    turning = next(i for i in r.items if i.check == "20 Turning")
    assert turning.result == "envelope" and turning.recommendation == "invest"
    assert "Ø350 exceeds LT-1 CNC Lathe's 300 mm capacity" in turning.reason


def test_prismatic_envelope_uses_sorted_travel():
    block = char("e", "envelope", "Overall size", nominal_value="900 × 80 × 60")
    r = feasibility.evaluate(ops((10, "milling", "vmc", False)), SHOP, [block])
    assert r.items[0].result == "envelope"
    ok = feasibility.evaluate(
        ops((10, "milling", "vmc", False)), SHOP, [char("e", "envelope", "Size", nominal_value="60 × 500 × 80")]
    )
    assert ok.items[0].result == "ok"


def test_tolerance_needs_a_planned_machine_and_names_the_one_that_could():
    plan = ops((10, "turning", "lt1", False))
    r = feasibility.evaluate(plan, SHOP, [JOURNAL])  # k6: 0.016 band → needs ≤ 0.008
    item = next(i for i in r.items if i.check == "Tightest tolerance")
    assert item.result == "tolerance" and "CG-1 Grinder could" in item.reason
    assert r.verdict == "not_feasible"
    with_grinding = plan + ops((20, "cylindrical_grinding", "cg1", False))
    assert feasibility.evaluate(with_grinding, SHOP, [JOURNAL, RA04]).verdict == "feasible"


def test_finish_failure():
    r = feasibility.evaluate(ops((10, "turning", "lt1", False)), SHOP, [RA04])
    assert next(i for i in r.items if i.check == "Finest surface finish").result == "finish"


def test_unsupported_and_unavailable_operations():
    plan = ops((10, "threading", None, False))
    assert feasibility.evaluate(plan, SHOP, []).items[0].result == "no_machine"
    down = [machine("cg1", "CG-1 Grinder", ["cylindrical_grinding"], available=False)]
    item = feasibility.evaluate(ops((10, "cylindrical_grinding", "cg1", False)), down, []).items[0]
    assert item.result == "no_machine" and "unavailable" in item.reason


def test_outsourcing_and_missing_operations():
    plan = FLANGE_PLAN + ops((40, "plating", None, True))
    zinc = char("z", "coating", "Coating", text_value="Zn 8-12µm")
    thread = char("t", "thread", "Thread", text_value="M18x1.5")
    r = feasibility.evaluate(plan, SHOP, [zinc, thread])
    assert r.verdict == "feasible_with_outsourcing"
    assert any(x.severity == "high" and "Thread" in x.message and "threading" in x.message for x in r.risks)


def test_reassigned_machine_is_a_risk_and_assumptions_explain_gaps():
    plan = ops((10, "turning", "gone", False))
    r = feasibility.evaluate(plan, SHOP, [])
    assert r.items[0].result == "ok" and "no longer in the master" in r.items[0].reason
    assert any("Reassign" in x.message for x in r.risks)
    assert "No confirmed diameter: swing capacity wasn't checked" in r.assumptions


# ── planning ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("family", "first", "count"),
    [
        ("shaft", "sawing", 7),
        ("flange", "sawing", 6),
        ("housing", "milling", 6),
        ("bracket", "sawing", 5),
        ("bush", "turning", 3),
        ("other", "turning", 3),
    ],
)
def test_plan_generation_per_family(family, first, count):
    plan = planning.generate(family, SHOP, [])
    assert plan.operations[0].operation_type == first and len(plan.operations) == count
    assert [o.sequence for o in plan.operations] == [10 * (i + 1) for i in range(count)]
    assert any("never estimated" in a for a in plan.assumptions)


def test_plan_adds_operations_the_drawing_needs_and_picks_capable_machines():
    hard = char("h", "hardness", "Hardness", text_value="58-62 HRC")
    plan = planning.generate("shaft", SHOP, [JOURNAL, hard, char("t", "thread", "Thread", text_value="M12x1.5")])
    types = [o.operation_type for o in plan.operations]
    assert types.index("heat_treatment") < types.index("cylindrical_grinding")
    assert "threading" in types  # no machine in SHOP threads: the op is planned and flagged as a risk
    ht = next(o for o in plan.operations if o.operation_type == "heat_treatment")
    assert ht.is_outsourced and ht.machine_id is None and "Hardness" in ht.reason
    grind = next(o for o in plan.operations if o.operation_type == "cylindrical_grinding")
    assert grind.machine_id == "cg1"
    assert any("threading" in r for r in plan.risks)


def test_envelope_steers_machine_choice():
    big = char("d", "diameter", "OD", nominal_value="114")
    plan = planning.generate("bush", SHOP, [big])
    assert plan.operations[0].machine_id == "lt1"  # LT-2 only swings 65 mm


def test_approval_needs_machine_and_times_for_machining_only():
    o = planning.OpForApproval
    problems = planning.approval_problems(
        [
            o(10, "turning", "lt1", False, D(30), D(5)),
            o(20, "boring", None, False, None, D(0)),
            o(30, "plating", None, True, None, None),
            o(40, "inspection", None, False, None, None),
        ],
        {"lt1"},
    )
    assert problems == ["20: assign a machine", "20: enter the setup time", "20: enter a cycle time above 0"]
    assert planning.approval_problems([], set()) == ["The plan has no operations"]


# ── tools and gauges ────────────────────────────────────────────────────────
def test_h7_bore_needs_a_plug_gauge_and_k6_a_snap_gauge():
    assert resources.gauge_for(BORE_H7, "flange").name == "Ø40 H7 plug gauge (GO/NO-GO)"
    assert resources.gauge_for(JOURNAL, "shaft").gauge_type == "snap"
    assert resources.gauge_for(OD, "flange").gauge_type == "caliper"  # 0.2 band
    thick = char("t", "linear_dim", "Thickness", nominal_value="28", upper_tol="0.05", lower_tol="-0.05")
    assert resources.gauge_for(thick, "flange").gauge_type == "micrometer"
    thread = resources.gauge_for(char("m", "thread", "Ports", text_value="4X M18x1.5"), "housing")
    assert (thread.gauge_type, thread.size) == ("thread_plug", "M18x1.5") and "assumed internal" in thread.assumption


def test_gauge_inventory_check():
    needs = resources.gauge_requirements(
        [BORE_H7, RA16, char("r2", "surface_finish", "Face", nominal_value="3.2")], "flange"
    )
    assert len(needs) == 2 and needs[1].characteristics == ["Bore finish", "Face"]  # one tester for both
    stock = [
        resources.GaugeItem("g1", "Plug gauge 40H7", "plug", "Ø40 H7", True),
        resources.GaugeItem("g2", "Roughness tester", "roughness_tester", "", False),
    ]
    lines = resources.check_gauges(needs, stock)
    assert [(ln.name, ln.status) for ln in lines] == [
        ("Plug gauge 40H7", "in_stock"),
        ("Roughness tester", "not_in_stock"),
    ]
    assert resources.check_gauges(needs, [])[0].status == "not_in_master"


def test_tool_check():
    tools = [resources.ToolItem("t1", "CNMG 120408 insert", True), resources.ToolItem("t2", "Tap M18x1.5", False)]
    plan = [
        resources.OpTools(10, "turning", False, (("t1", "CNMG 120408 insert"),)),
        resources.OpTools(20, "boring", False, ()),
        resources.OpTools(30, "tapping", False, (("t2", "Tap M18x1.5"),)),
        resources.OpTools(40, "tapping", False, ((None, "Tap M10"),)),
    ]
    lines = resources.check_tools(
        plan, tools, [char("m", "thread", "Ports", text_value="M18x1.5"), char("n", "thread", "Side", text_value="M8")]
    )
    got = {(ln.name, ln.status) for ln in lines}
    assert ("CNMG 120408 insert", "in_stock") in got
    assert ("Cutting tool for 20 boring", "missing") in got
    assert ("Tap M18x1.5", "not_in_stock") in got and ("Tap M10", "not_in_master") in got
    assert ("Tap M8", "missing") in got  # drawing thread with no matching tool


# ── quality ─────────────────────────────────────────────────────────────────
def test_quality_plan_rows():
    mat = char("m", "material", "Material", text_value="EN8 (080M40)")
    rows, assumptions = quality.generate(
        [BORE_H7, RA16, mat, char("n", "note", "Note", text_value="Break edges")], "flange"
    )
    assert [r.characteristic for r in rows] == ["Bore", "Bore finish", "Material"]
    bore = rows[0]
    assert (bore.specification, bore.gauge, bore.is_critical, bore.sample_size) == (
        "Ø40 H7 (+0.025 / 0)",
        "Ø40 H7 plug gauge (GO/NO-GO)",
        True,
        "5",
    )
    assert rows[1].specification == "Ra ≤ 1.6 µm" and rows[2].stage == "incoming"
    assert any("control plan" in a for a in assumptions)


# ── VA/VE ───────────────────────────────────────────────────────────────────
SNAPSHOT = {
    "quantities": [500, 1000],
    "material": {
        "description": "20MnCr5",
        "material_id": "m1",
        "rate_per_kg": "96",
        "scrap_rate_per_kg": "30",
        "gross_weight_kg": "4.2",
        "net_weight_kg": "2.9",
        "wastage_pct": "0",
    },
    "operations": [
        {
            "description": "Turn",
            "machine_id": "lt1",
            "machine_rate_per_hour": "650",
            "labour_rate_per_hour": "150",
            "setup_minutes": "60",
            "cycle_minutes": "14",
            "operators": "1",
        },
        {
            "description": "Grind",
            "machine_id": "cg1",
            "machine_rate_per_hour": "900",
            "labour_rate_per_hour": "180",
            "setup_minutes": "30",
            "cycle_minutes": "9",
            "operators": "1",
        },
    ],
    "tooling": [],
    "one_time": [],
    "secondary": [],
    "rejection_pct": "2",
    "overhead_pct": "12",
    "profit_pct": "15",
}
SHAFT_PLAN = ops((10, "turning", "lt1", False), (20, "cylindrical_grinding", "cg1", False))


def test_snapshot_round_trip_is_exact():
    first = calculate_estimate(from_snapshot(SNAPSHOT), [500]).results[0]
    assert first.price_per_piece == calculate_estimate(from_snapshot(SNAPSHOT), [500]).results[0].price_per_piece


def test_relaxing_ground_features_saving_equals_two_engine_runs():
    [p] = [x for x in vave.analyse([JOURNAL, RA04], SHAFT_PLAN, SHOP, SNAPSHOT, []) if x.rule == "relax_for_grinding"]
    assert "Journal to a band of 0.02 mm" in p.rationale and "Journal finish to Ra 0.8 µm" in p.rationale
    without = {**SNAPSHOT, "operations": SNAPSHOT["operations"][:1]}
    base = calculate_estimate(from_snapshot(SNAPSHOT), [500, 1000]).results
    new = calculate_estimate(from_snapshot(without), [500, 1000]).results
    for row, b, n in zip(p.savings, base, new, strict=True):
        assert D(row["saving"]) == b.price_per_piece - n.price_per_piece > 0
    assert any("design authority" in r for r in p.risks)


def test_grinding_not_needed_when_turning_holds_the_spec():
    loose = char("j", "diameter", "Journal", nominal_value="35", upper_tol="0.05", lower_tol="-0.05")
    [p] = vave.analyse([loose], SHAFT_PLAN, SHOP, None, [])
    assert p.rule == "grinding_not_needed" and not p.quantified
    assert "No estimate is saved yet" in p.assumptions[-1]


def test_alternative_material_scales_weight_by_density_and_skips_dearer_grades():
    mats = [
        vave.MaterialOption("m1", "20MnCr5", "Alloy steel", D(7850), D(96), D(30)),
        vave.MaterialOption("m2", "16MnCr5", "Alloy steel", D(7850), D(88), D(30)),
        vave.MaterialOption("m3", "EN36", "Alloy steel", D(7850), D(140), D(30)),
        vave.MaterialOption("m4", "AL 6061", "Aluminium", D(2700), D(10), D(5)),
    ]
    props = [
        p
        for p in vave.analyse([], ops((10, "turning", "lt1", False)), SHOP, SNAPSHOT, mats)
        if p.rule == "alternative_material"
    ]
    assert [p.title for p in props] == ["Use 16MnCr5 instead of 20MnCr5"]
    changed = {**SNAPSHOT, "material": {**SNAPSHOT["material"], "rate_per_kg": "88", "material_id": "m2"}}
    expected = (
        calculate_estimate(from_snapshot(SNAPSHOT), [500]).results[0].price_per_piece
        - calculate_estimate(from_snapshot(changed), [500]).results[0].price_per_piece
    )
    assert D(props[0].savings[0]["saving"]) == expected


def test_insource_is_suggested_but_not_priced():
    plan = ops((10, "turning", "lt1", False), (20, "cylindrical_grinding", None, True))
    [p] = [x for x in vave.analyse([], plan, SHOP, SNAPSHOT, []) if x.rule == "insource"]
    assert p.change["machines"] == ["CG-1 Grinder"]
    assert not p.quantified and p.savings == []


def test_fit_codes_without_written_limits_are_flagged_not_guessed():
    k6 = char("j", "diameter", "Journal", nominal_value="35", fit_code="k6")  # limits not written on the drawing
    r = feasibility.evaluate(ops((10, "turning", "lt1", False)), SHOP, [k6])
    assert not any(i.check == "Tightest tolerance" for i in r.items)
    assert any("Journal Ø35 k6" in x.message and "wasn't checked" in x.message for x in r.risks)
    rows, _ = quality.generate([k6], "shaft")
    assert rows[0].specification == "Ø35 k6 (limits per ISO 286)"
    [p] = vave.analyse([k6, RA04], SHAFT_PLAN, SHOP, None, [])
    assert p.rule == "relax_for_grinding" and "may still need grinding" in p.risks[0]
    assert p.rationale.startswith("Of the values that could be checked")
