"""Cross-document consistency rules. Each rule yields zero or more findings."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from difflib import SequenceMatcher
from typing import Any, Callable, Iterator

from . import reference as ref

ERROR, WARNING = "error", "warning"

REQUIRED = {
    "invoice": ["number", "seller", "buyer", "currency", "incoterm", "country_of_origin", "items", "total_amount"],
    "packing_list": ["consignee", "packages", "items", "total_gross_weight_kg"],
    "bill_of_lading": ["number", "shipper", "consignee", "packages", "gross_weight_kg"],
}


@dataclass
class Finding:
    code: str
    severity: str
    message: str
    path: str = ""
    expected: Any = None
    actual: Any = None
    # When set, the agent may write `expected` to `path` without a human.
    auto_fix: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _close(a: float, b: float, rel: float = 0.0, abs_tol: float = 0.005) -> bool:
    return abs(a - b) <= max(abs_tol, rel * max(abs(a), abs(b)))


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


_SUFFIXES = re.compile(
    r"\b(co|company|corp|corporation|inc|incorporated|ltd|limited|llc|gmbh|pte|plc|sa|bv|ag|kk)\b"
)


def normalise_party(name: str) -> str:
    name = re.sub(r"[^a-z0-9 ]+", " ", str(name).lower())
    return " ".join(_SUFFIXES.sub(" ", name).split())


def party_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalise_party(a), normalise_party(b)).ratio()


def _items(doc: dict[str, Any]) -> list[dict[str, Any]]:
    items = doc.get("items")
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _by_sku(doc: dict[str, Any], field: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for item in _items(doc):
        value = _num(item.get(field))
        if value is not None and item.get("sku") is not None:
            out[str(item["sku"])] = out.get(str(item["sku"]), 0.0) + value
    return out


def check_required(s: dict) -> Iterator[Finding]:
    for kind, fields in REQUIRED.items():
        if kind not in s:
            yield Finding("DOC_MISSING", ERROR, f"{kind} is missing from the document set", kind)
            continue
        for f in fields:
            if s[kind].get(f) in (None, "", []):
                yield Finding("FIELD_MISSING", ERROR, f"{kind}.{f} is required", f"{kind}.{f}")


def check_invoice_arithmetic(s: dict) -> Iterator[Finding]:
    inv = s.get("invoice", {})
    total = 0.0
    complete = True
    for i, item in enumerate(_items(inv)):
        qty, price, amount = (_num(item.get(k)) for k in ("quantity", "unit_price", "amount"))
        if qty is None or price is None:
            complete = False
            yield Finding("LINE_INCOMPLETE", ERROR, f"invoice line {i + 1} needs quantity and unit_price",
                          f"invoice.items[{i}]")
            continue
        if qty <= 0 or price < 0:
            yield Finding("LINE_NONPOSITIVE", ERROR, f"invoice line {i + 1} has a non-positive quantity or price",
                          f"invoice.items[{i}]", actual={"quantity": qty, "unit_price": price})
        expected = round(qty * price, 2)
        total += expected
        if amount is None or not _close(amount, expected):
            yield Finding("LINE_AMOUNT", ERROR,
                          f"invoice line {i + 1}: amount should be quantity x unit price",
                          f"invoice.items[{i}].amount", expected, amount, auto_fix=True)
    declared = _num(inv.get("total_amount"))
    if complete and _items(inv) and declared is not None and not _close(declared, round(total, 2)):
        yield Finding("INVOICE_TOTAL", ERROR, "invoice total does not equal the sum of its lines",
                      "invoice.total_amount", round(total, 2), declared, auto_fix=True)


def check_quantities(s: dict) -> Iterator[Finding]:
    if "invoice" not in s or "packing_list" not in s:
        return
    inv, pl = _by_sku(s["invoice"], "quantity"), _by_sku(s["packing_list"], "quantity")
    for sku in sorted(inv.keys() - pl.keys()):
        yield Finding("SKU_NOT_PACKED", ERROR, f"SKU {sku} is invoiced but not on the packing list",
                      "packing_list.items", actual=sku)
    for sku in sorted(pl.keys() - inv.keys()):
        yield Finding("SKU_NOT_INVOICED", ERROR, f"SKU {sku} is packed but not invoiced",
                      "invoice.items", actual=sku)
    for sku in sorted(inv.keys() & pl.keys()):
        if not _close(inv[sku], pl[sku]):
            yield Finding("QUANTITY_MISMATCH", ERROR,
                          f"SKU {sku}: invoice quantity differs from packing list",
                          f"packing_list.items[sku={sku}].quantity", inv[sku], pl[sku])


def check_weights(s: dict, tolerance: float = 0.01) -> Iterator[Finding]:
    pl = s.get("packing_list", {})
    net_sum = gross_sum = 0.0
    have_net = have_gross = bool(_items(pl))
    for i, item in enumerate(_items(pl)):
        net, gross = _num(item.get("net_weight_kg")), _num(item.get("gross_weight_kg"))
        have_net &= net is not None
        have_gross &= gross is not None
        net_sum += net or 0.0
        gross_sum += gross or 0.0
        if net is not None and gross is not None and net > gross + 1e-9:
            yield Finding("NET_OVER_GROSS", ERROR, f"packing line {i + 1}: net weight exceeds gross weight",
                          f"packing_list.items[{i}]", actual={"net": net, "gross": gross})
    for label, have, total, field in (
        ("net", have_net, net_sum, "total_net_weight_kg"),
        ("gross", have_gross, gross_sum, "total_gross_weight_kg"),
    ):
        declared = _num(pl.get(field))
        if have and declared is not None and not _close(declared, total, abs_tol=0.05):
            yield Finding("WEIGHT_TOTAL", ERROR, f"packing list total {label} weight does not equal the sum of lines",
                          f"packing_list.{field}", round(total, 3), declared, auto_fix=True)
    bl_gross = _num(s.get("bill_of_lading", {}).get("gross_weight_kg"))
    pl_gross = gross_sum if have_gross else _num(pl.get("total_gross_weight_kg"))
    if bl_gross is not None and pl_gross is not None and not _close(bl_gross, pl_gross, rel=tolerance):
        yield Finding("BL_WEIGHT", ERROR,
                      f"bill of lading gross weight differs from packing list by more than {tolerance:.0%}",
                      "bill_of_lading.gross_weight_kg", round(pl_gross, 3), bl_gross)


def check_packages(s: dict) -> Iterator[Finding]:
    pl = _num(s.get("packing_list", {}).get("packages"))
    bl = _num(s.get("bill_of_lading", {}).get("packages"))
    if pl is not None and bl is not None and pl != bl:
        yield Finding("PACKAGE_COUNT", ERROR, "package count differs between packing list and bill of lading",
                      "bill_of_lading.packages", pl, bl)


def check_parties(s: dict, threshold: float = 0.85) -> Iterator[Finding]:
    inv, pl, bl = (s.get(k, {}) for k in ("invoice", "packing_list", "bill_of_lading"))
    pairs = [
        ("buyer", inv.get("buyer"), "packing_list.consignee", pl.get("consignee")),
        ("buyer", inv.get("buyer"), "bill_of_lading.consignee", bl.get("consignee")),
        ("seller", inv.get("seller"), "bill_of_lading.shipper", bl.get("shipper")),
    ]
    for role, a, path, b in pairs:
        if not a or not b:
            continue
        if str(b).strip().upper().startswith("TO ORDER"):
            continue  # negotiable B/L, consignee is the bank or blank by design
        score = party_similarity(a, b)
        if score < threshold:
            yield Finding("PARTY_MISMATCH", ERROR, f"invoice {role} and {path} look like different parties "
                          f"(similarity {score:.2f})", path, a, b)
        elif normalise_party(a) != normalise_party(b):
            yield Finding("PARTY_SPELLING", WARNING, f"invoice {role} and {path} are spelled differently",
                          path, a, b)


def check_hs_codes(s: dict) -> Iterator[Finding]:
    for i, item in enumerate(_items(s.get("invoice", {}))):
        path = f"invoice.items[{i}].hs_code"
        code = item.get("hs_code")
        if code in (None, ""):
            yield Finding("HS_MISSING", ERROR, f"invoice line {i + 1} has no HS code", path)
            continue
        if not isinstance(code, str):
            yield Finding("HS_NOT_TEXT", WARNING, f"invoice line {i + 1}: HS code must be text, "
                          "a number loses leading zeros", path, actual=code)
        digits = re.sub(r"[.\s-]", "", str(code))
        if not digits.isdigit() or not 6 <= len(digits) <= 10:
            yield Finding("HS_FORMAT", ERROR, f"invoice line {i + 1}: HS code must have 6 to 10 digits",
                          path, actual=code)
            continue
        chapter = digits[:2]
        if chapter in ref.INVALID_HS_CHAPTERS:
            yield Finding("HS_CHAPTER", ERROR, f"invoice line {i + 1}: HS chapter {chapter} does not exist",
                          path, actual=code)
            continue
        description = str(item.get("description", "")).lower()
        expected: set[str] = set()
        for keyword, chapters in ref.HS_CHAPTER_HINTS.items():
            if re.search(rf"\b{re.escape(keyword)}s?\b", description):
                expected |= chapters
        if expected and chapter not in expected:
            yield Finding("HS_DESCRIPTION", WARNING,
                          f"invoice line {i + 1}: '{item.get('description')}' usually classifies in chapter "
                          f"{'/'.join(sorted(expected))}, not {chapter}", path, sorted(expected), code)


def check_terms(s: dict) -> Iterator[Finding]:
    inv, bl = s.get("invoice", {}), s.get("bill_of_lading", {})
    incoterm = str(inv.get("incoterm") or "").split()[0:1]
    if incoterm:
        term = incoterm[0].upper()
        if term not in ref.INCOTERMS_2020:
            yield Finding("INCOTERM", ERROR, f"{term} is not an Incoterms 2020 rule", "invoice.incoterm", actual=term)
        elif term in ref.SEA_ONLY_INCOTERMS and str(bl.get("mode", "sea")).lower() != "sea":
            yield Finding("INCOTERM_MODE", WARNING, f"{term} is for sea freight only, shipment mode is {bl['mode']}",
                          "invoice.incoterm", actual=term)
    currency = inv.get("currency")
    if currency and str(currency).upper() not in ref.CURRENCIES:
        yield Finding("CURRENCY", ERROR, f"{currency} is not a recognised ISO 4217 currency",
                      "invoice.currency", actual=currency)
    origin = inv.get("country_of_origin")
    if origin and str(origin).upper() not in ref.COUNTRIES:
        yield Finding("ORIGIN", WARNING, f"country of origin {origin!r} is not a known ISO 3166 alpha-2 code",
                      "invoice.country_of_origin", actual=origin)


def check_references(s: dict) -> Iterator[Finding]:
    inv_no = s.get("invoice", {}).get("number")
    for kind in ("packing_list", "bill_of_lading"):
        ref_no = s.get(kind, {}).get("invoice_number")
        if inv_no and ref_no and str(ref_no).strip() != str(inv_no).strip():
            yield Finding("INVOICE_REFERENCE", ERROR, f"{kind} refers to a different invoice number",
                          f"{kind}.invoice_number", inv_no, ref_no)


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def check_dates(s: dict) -> Iterator[Finding]:
    inv_raw = s.get("invoice", {}).get("date")
    bl_raw = s.get("bill_of_lading", {}).get("on_board_date")
    for path, raw in (("invoice.date", inv_raw), ("bill_of_lading.on_board_date", bl_raw)):
        if raw and _parse_date(raw) is None:
            yield Finding("DATE_FORMAT", WARNING, f"{path} is not an ISO date (YYYY-MM-DD)", path, actual=raw)
    inv_date, bl_date = _parse_date(inv_raw), _parse_date(bl_raw)
    if inv_date and bl_date and (bl_date - inv_date).days > 180:
        yield Finding("DATE_GAP", WARNING, "goods shipped more than 180 days after the invoice date",
                      "bill_of_lading.on_board_date", actual=bl_raw)


Rule = Callable[[dict], Iterator[Finding]]
ALL_RULES: list[Rule] = [
    check_required, check_invoice_arithmetic, check_quantities, check_weights, check_packages,
    check_parties, check_hs_codes, check_terms, check_references, check_dates,
]
