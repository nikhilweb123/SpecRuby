"""Tool and gauge requirements, and the inventory check against the tool and gauge masters.

Gauges follow from confirmed characteristics (an H7 bore needs a plug gauge, a k6 journal a snap gauge, a thread a
thread gauge, Ra a roughness tester). Tools come from what the engineer listed per operation, plus a check that
every in-house machining operation has one and that threads have a matching tap or threading tool.
"""

import re
from dataclasses import dataclass, field

from engines.engineering.common import MANUAL_OPS, VENDOR_OPS, Char, band, dec

SIZED = frozenset({"plug", "snap", "ring", "thread_plug", "thread_ring"})
GAUGE_TYPES = (
    "plug",
    "snap",
    "ring",
    "thread_plug",
    "thread_ring",
    "micrometer",
    "bore_gauge",
    "caliper",
    "roughness_tester",
    "hardness_tester",
    "coating_gauge",
    "other",
)


def size_key(text: str | None) -> str:
    return re.sub(r"[^a-z0-9.]", "", (text or "").lower().replace("ø", "").replace("×", "x"))


@dataclass
class GaugeNeed:
    gauge_type: str
    size: str  # "" for general instruments
    name: str
    characteristics: list[str] = field(default_factory=list)
    characteristic_ids: list[str] = field(default_factory=list)
    assumption: str | None = None


def gauge_for(c: Char, family: str) -> GaugeNeed | None:
    """The gauge or instrument a characteristic is checked with (None when it isn't inspected by a gauge)."""
    t = c.characteristic_type
    if c.fit_code and c.nominal_value:
        hole = c.fit_code[:1].isupper()
        size = f"Ø{c.nominal_value} {c.fit_code}"
        return GaugeNeed("plug" if hole else "snap", size, f"{size} {'plug' if hole else 'snap'} gauge (GO/NO-GO)")
    if t == "thread":
        thread = (c.text_value or c.nominal_value or c.label).strip()
        thread = re.sub(r"^\d+\s*[xX×]\s*", "", thread)  # "4X M18x1.5" → "M18x1.5"
        external = family == "shaft"
        kind = "thread_ring" if external else "thread_plug"
        return GaugeNeed(
            kind,
            thread,
            f"{thread} thread {'ring' if external else 'plug'} gauge",
            assumption=f"{thread}: assumed {'external' if external else 'internal'} from the part family; "
            "change the gauge type if that's wrong",
        )
    if t == "surface_finish":
        return GaugeNeed("roughness_tester", "", "Surface roughness tester")
    if t == "hardness":
        return GaugeNeed("hardness_tester", "", "Hardness tester")
    if t == "heat_treatment":  # case depth: sectioned sample, microhardness traverse
        return GaugeNeed("hardness_tester", "micro", "Microhardness tester (sectioned sample)")
    if t == "coating":
        return GaugeNeed("coating_gauge", "", "Coating thickness gauge")
    b = band(c)
    if b is not None:
        # 10:1 rule: the instrument's resolution must be at most a tenth of the tolerance band
        if b < dec("0.01"):
            return GaugeNeed("other", "", "Comparator or CMM (0.0001 mm)")
        if b < dec("0.2"):
            return GaugeNeed("micrometer", "", "Micrometer (0.001 mm)")
        return GaugeNeed("caliper", "", "Vernier caliper (0.02 mm)")
    return None


def gauge_requirements(chars: list[Char], family: str) -> list[GaugeNeed]:
    needs: dict[tuple[str, str], GaugeNeed] = {}
    for c in chars:
        g = gauge_for(c, family)
        if g is None:
            continue
        key = (g.gauge_type, size_key(g.size))
        merged = needs.setdefault(key, g)
        merged.characteristics.append(c.label)
        merged.characteristic_ids.append(c.id)
    return list(needs.values())


@dataclass(frozen=True)
class GaugeItem:
    id: str
    name: str
    gauge_type: str
    size: str
    in_stock: bool


@dataclass(frozen=True)
class ToolItem:
    id: str
    name: str
    in_stock: bool


@dataclass(frozen=True)
class OpTools:
    sequence: int
    operation_type: str
    is_outsourced: bool
    tools: tuple[tuple[str | None, str], ...]  # (tool_id or None, name)


@dataclass
class ResourceLine:
    kind: str  # tool | gauge
    name: str
    status: str  # in_stock | not_in_stock | not_in_master | missing
    used_for: list[str]
    master_id: str | None = None
    note: str = ""


def check_gauges(needs: list[GaugeNeed], gauges: list[GaugeItem]) -> list[ResourceLine]:
    lines = []
    for need in needs:
        if need.gauge_type in SIZED:
            matches = [g for g in gauges if g.gauge_type == need.gauge_type and size_key(g.size) == size_key(need.size)]
        else:
            matches = [g for g in gauges if g.gauge_type == need.gauge_type]
        stocked = [g for g in matches if g.in_stock]
        pick = (stocked or matches or [None])[0]
        status = "in_stock" if stocked else "not_in_stock" if matches else "not_in_master"
        lines.append(
            ResourceLine(
                "gauge",
                pick.name if pick else need.name,
                status,
                need.characteristics,
                pick.id if pick else None,
                need.assumption or "",
            )
        )
    return lines


def check_tools(ops: list[OpTools], tools: list[ToolItem], chars: list[Char]) -> list[ResourceLine]:
    by_id = {t.id: t for t in tools}
    lines: dict[str, ResourceLine] = {}
    for op in sorted(ops, key=lambda o: o.sequence):
        where = f"{op.sequence} {op.operation_type.replace('_', ' ')}"
        if op.is_outsourced or op.operation_type in VENDOR_OPS or op.operation_type in MANUAL_OPS:
            for tool_id, name in op.tools:  # still list what the engineer wrote for manual ops (e.g. deburr tool)
                _add_tool(lines, by_id, tool_id, name, where)
            continue
        if not op.tools:
            lines[f"missing:{op.sequence}"] = ResourceLine(
                "tool", f"Cutting tool for {where}", "missing", [where], note="No tool listed for this operation"
            )
        for tool_id, name in op.tools:
            _add_tool(lines, by_id, tool_id, name, where)
        if op.operation_type in ("tapping", "threading"):
            listed = " ".join(size_key(n) for _, n in op.tools)
            for c in chars:
                if c.characteristic_type != "thread":
                    continue
                thread = re.sub(r"^\d+\s*[xX×]\s*", "", (c.text_value or c.label).strip())
                core = size_key(thread.split("-")[0])
                if core and core not in listed:
                    lines[f"thread:{core}"] = ResourceLine(
                        "tool",
                        f"{'Tap' if op.operation_type == 'tapping' else 'Threading tool'} {thread}",
                        "missing",
                        [where, c.label],
                        note="The drawing calls for this thread; no listed tool matches its size",
                    )
    return list(lines.values())


def _add_tool(lines: dict, by_id: dict, tool_id: str | None, name: str, where: str) -> None:
    master = by_id.get(tool_id or "")
    key = f"id:{master.id}" if master else f"name:{size_key(name)}"
    if key in lines:
        lines[key].used_for.append(where)
        return
    if master:
        status = "in_stock" if master.in_stock else "not_in_stock"
        lines[key] = ResourceLine("tool", master.name, status, [where], master.id)
    else:
        lines[key] = ResourceLine("tool", name, "not_in_master", [where], note="Not in the tool master")


def summary(lines: list[ResourceLine]) -> dict:
    return {
        "to_procure": [ln.name for ln in lines if ln.status != "in_stock"],
        "count": len(lines),
        "in_stock": sum(1 for ln in lines if ln.status == "in_stock"),
    }
