import copy
import json
from pathlib import Path

import pytest

from tradedoc import audit, load_shipment, parse_text_document
from tradedoc.cli import main
from tradedoc.rules import normalise_party, party_similarity

EXAMPLES = Path(__file__).parent.parent / "examples"


@pytest.fixture
def clean():
    return json.loads((EXAMPLES / "clean_shipment.json").read_text())


def codes(report):
    return {f.code for f in report.findings}


def test_clean_shipment_clears_with_declaration(clean):
    report = audit(clean)
    assert report.decision == "clear"
    assert report.findings == [] and report.fixes_applied == []
    decl = report.declaration
    assert decl["total_value"] == 19800.0
    assert [l["hs_code"] for l in decl["lines"]] == ["85044090", "85395200"]
    assert decl["lines"][1]["net_weight_kg"] == 540.0


def test_arithmetic_is_fixed_and_cascades_to_total(clean):
    clean["invoice"]["items"][0]["unit_price"] = 0.90  # amount and total are now both stale
    report = audit(clean)
    assert report.decision == "review"
    assert [f.code for f in report.fixes_applied] == ["LINE_AMOUNT", "INVOICE_TOTAL"]
    assert report.corrected["invoice"]["items"][0]["amount"] == 10800.0
    assert report.corrected["invoice"]["total_amount"] == 20400.0
    assert clean["invoice"]["total_amount"] == 19800.0  # input untouched


def test_no_fix_mode_holds_on_arithmetic(clean):
    clean["invoice"]["total_amount"] = 1.0
    report = audit(clean, auto_fix=False)
    assert report.decision == "hold" and codes(report) == {"INVOICE_TOTAL"}
    assert report.declaration is None


def test_problem_shipment_is_held():
    report = audit(load_shipment(EXAMPLES / "problem_shipment.json"))
    assert report.decision == "hold"
    assert codes(report) == {
        "QUANTITY_MISMATCH", "BL_WEIGHT", "PACKAGE_COUNT", "PARTY_SPELLING", "PARTY_MISMATCH", "HS_DESCRIPTION",
    }
    assert [f.code for f in report.fixes_applied] == ["LINE_AMOUNT"]
    assert report.declaration is None


@pytest.mark.parametrize(
    "mutate, code",
    [
        (lambda s: s["invoice"]["items"][0].update(hs_code="85"), "HS_FORMAT"),
        (lambda s: s["invoice"]["items"][0].update(hs_code="7701.00.00"), "HS_CHAPTER"),
        (lambda s: s["invoice"]["items"][0].pop("hs_code"), "HS_MISSING"),
        (lambda s: s["invoice"].update(incoterm="FOBB Kaohsiung"), "INCOTERM"),
        (lambda s: s["invoice"].update(currency="USDT"), "CURRENCY"),
        (lambda s: s["packing_list"].update(invoice_number="INV-1"), "INVOICE_REFERENCE"),
        (lambda s: s["packing_list"]["items"].pop(), "SKU_NOT_PACKED"),
        (lambda s: s["invoice"]["items"].pop(), "SKU_NOT_INVOICED"),
        (lambda s: s["packing_list"]["items"][0].update(net_weight_kg=700.0), "NET_OVER_GROSS"),
        (lambda s: s.pop("bill_of_lading"), "DOC_MISSING"),
        (lambda s: s["invoice"].update(buyer=""), "FIELD_MISSING"),
        (lambda s: s["invoice"]["items"][0].update(quantity=-5), "LINE_NONPOSITIVE"),
    ],
)
def test_single_defects_hold(clean, mutate, code):
    mutate(clean)
    report = audit(clean)
    assert code in codes(report)
    assert report.decision == "hold"


def test_warnings_only_go_to_review(clean):
    clean["invoice"]["country_of_origin"] = "Taiwan"
    clean["bill_of_lading"]["on_board_date"] = "2027-08-01"
    clean["bill_of_lading"]["mode"] = "air"
    report = audit(clean)
    assert report.decision == "review"
    assert codes(report) == {"ORIGIN", "DATE_GAP", "INCOTERM_MODE"}
    assert report.declaration is not None


def test_bl_weight_tolerance(clean):
    clean["bill_of_lading"]["gross_weight_kg"] = 1115.0  # 0.7% off
    assert audit(clean).decision == "clear"
    clean["bill_of_lading"]["gross_weight_kg"] = 1125.0  # 1.6% off
    assert "BL_WEIGHT" in codes(audit(clean))


def test_party_matching():
    assert normalise_party("Formosa Optoelectronics Co., Ltd.") == "formosa optoelectronics"
    assert party_similarity("ACME Trading Ltd", "Acme Trading Limited") == 1.0
    assert party_similarity("ACME Trading Ltd", "Zenith Logistics") < 0.5


def test_to_order_bill_of_lading_is_not_a_party_mismatch(clean):
    clean["bill_of_lading"]["consignee"] = "TO ORDER OF DEUTSCHE BANK"
    assert audit(clean).decision == "clear"


def test_text_parsing_keeps_codes_and_numbers():
    doc = parse_text_document((EXAMPLES / "text_shipment" / "invoice.txt").read_text())
    assert doc["number"] == "INV-7731"
    assert doc["total_amount"] == 16570.0
    assert doc["items"][0] == {
        "sku": "GP-200", "description": "Gear pump 200 bar", "hs_code": "8413.60.00",
        "quantity": 40, "unit_price": 310.0, "amount": 12400.0,
    }
    assert parse_text_document("sku | hs_code\n0042 | 0902.10")["items"][0] == {"sku": "0042", "hs_code": "0902.10"}
    with pytest.raises(ValueError):
        parse_text_document("a | b\n1 | 2 | 3")


def test_text_directory_shipment_fixes_total():
    report = audit(load_shipment(EXAMPLES / "text_shipment"))
    assert report.decision == "review"
    assert report.fixes_applied[0].expected == 16750.0
    assert codes(report) == set()


def test_custom_extractor_is_used(tmp_path, clean):
    for kind, doc in clean.items():
        (tmp_path / f"{kind}.pdf.txt").write_text(json.dumps(doc))
    shipment = load_shipment(tmp_path, extractor=json.loads)
    assert audit(shipment).decision == "clear"


def test_cli(tmp_path, capsys):
    out = tmp_path / "decl.json"
    assert main(["audit", str(EXAMPLES / "clean_shipment.json"), "--declaration", str(out)]) == 0
    assert json.loads(out.read_text())["invoice_number"] == "INV-2026-0412"
    assert main(["audit", str(EXAMPLES / "problem_shipment.json"), "--json"]) == 2
    payload = capsys.readouterr().out
    assert '"decision": "hold"' in payload
    assert main(["audit", str(tmp_path / "missing.json")]) == 1
