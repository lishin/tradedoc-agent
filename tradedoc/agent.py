"""Run the rules, apply safe fixes, decide, and draft the customs declaration."""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from .rules import ALL_RULES, ERROR, Finding, Rule

CLEAR, REVIEW, HOLD = "clear", "review", "hold"
_STEP = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def _set_path(doc: dict, path: str, value: Any) -> None:
    steps = [name if name else int(index) for name, index in _STEP.findall(path)]
    node: Any = doc
    for step in steps[:-1]:
        node = node[step]
    node[steps[-1]] = value


@dataclass
class AuditReport:
    decision: str
    findings: list[Finding]
    fixes_applied: list[Finding] = field(default_factory=list)
    corrected: dict[str, Any] = field(default_factory=dict)
    declaration: dict[str, Any] | None = None

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == ERROR]

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "findings": [f.to_dict() for f in self.findings],
            "fixes_applied": [f.to_dict() for f in self.fixes_applied],
            "declaration": self.declaration,
        }


def run_rules(shipment: dict, rules: list[Rule] | None = None) -> list[Finding]:
    return [f for rule in (rules or ALL_RULES) for f in rule(shipment)]


def audit(shipment: dict, auto_fix: bool = True, rules: list[Rule] | None = None) -> AuditReport:
    """Audit a shipment document set.

    Arithmetic slips (line amount, invoice total, weight totals) are corrected in a
    copy of the shipment and re-checked. Anything that needs a human to look at the
    goods or the counterparty stays open and holds the filing.
    """
    corrected = copy.deepcopy(shipment)
    applied: list[Finding] = []
    findings = run_rules(corrected, rules)
    if auto_fix:
        for _ in range(5):  # fixing a line amount can expose a wrong total
            fixable = [f for f in findings if f.auto_fix and f.path and f.expected is not None]
            if not fixable:
                break
            for f in fixable:
                _set_path(corrected, f.path, f.expected)
            applied.extend(fixable)
            findings = run_rules(corrected, rules)

    if any(f.severity == ERROR for f in findings):
        decision = HOLD
    elif findings or applied:
        decision = REVIEW
    else:
        decision = CLEAR
    declaration = build_declaration(corrected) if decision != HOLD else None
    return AuditReport(decision, findings, applied, corrected, declaration)


def build_declaration(shipment: dict) -> dict[str, Any]:
    """Draft declaration: one line per HS code with summed value, quantity and net weight."""
    inv, pl, bl = (shipment.get(k, {}) for k in ("invoice", "packing_list", "bill_of_lading"))
    net_by_sku = {str(i.get("sku")): i.get("net_weight_kg") for i in pl.get("items", [])}
    lines: dict[str, dict[str, Any]] = {}
    for item in inv.get("items", []):
        hs = re.sub(r"[.\s-]", "", str(item["hs_code"]))
        line = lines.setdefault(hs, {"hs_code": hs, "descriptions": [], "quantity": 0, "value": 0.0,
                                     "net_weight_kg": 0.0})
        if item.get("description") not in line["descriptions"]:
            line["descriptions"].append(item.get("description"))
        line["quantity"] += item["quantity"]
        line["value"] = round(line["value"] + item["amount"], 2)
        net = net_by_sku.get(str(item.get("sku")))
        if isinstance(net, (int, float)):
            line["net_weight_kg"] = round(line["net_weight_kg"] + net, 3)
    return {
        "invoice_number": inv.get("number"),
        "bill_of_lading_number": bl.get("number"),
        "exporter": inv.get("seller"),
        "importer": inv.get("buyer"),
        "incoterm": inv.get("incoterm"),
        "currency": inv.get("currency"),
        "country_of_origin": inv.get("country_of_origin"),
        "port_of_loading": bl.get("port_of_loading"),
        "port_of_discharge": bl.get("port_of_discharge"),
        "packages": bl.get("packages"),
        "gross_weight_kg": bl.get("gross_weight_kg"),
        "total_value": inv.get("total_amount"),
        "lines": sorted(lines.values(), key=lambda l: l["hs_code"]),
    }
