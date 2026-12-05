# tradedoc-agent

Cross-checks the three documents behind an export shipment (commercial invoice, packing
list, bill of lading) before customs filing. It fixes arithmetic slips itself, holds the
shipment when the documents disagree, and drafts the declaration when they agree.

Standard library only. Runs offline; an OCR/LLM extractor plugs in as one function.

## Why

A freight forwarder or customs broker clerk compares these documents line by line for
every shipment. A mismatch found by customs instead means amendment fees, demurrage and
a delayed container. This does the comparison in milliseconds and leaves the clerk only
the shipments that need a decision.

## Install

```bash
pip install -e ".[dev]"
```

## Use

```bash
tradedoc audit examples/clean_shipment.json --declaration declaration.json
tradedoc audit examples/problem_shipment.json          # exit code 2 = hold
tradedoc audit examples/text_shipment                  # directory of text exports
tradedoc audit examples/problem_shipment.json --json   # machine-readable report
```

```
decision: HOLD
  fixed    LINE_AMOUNT        invoice.items[1].amount: 9000.0 -> 9600.0
  error    QUANTITY_MISMATCH  SKU LED-A60-9W: invoice quantity differs from packing list
  error    BL_WEIGHT          bill of lading gross weight differs from packing list by more than 1%
  error    PARTY_MISMATCH     invoice buyer and bill_of_lading.consignee look like different parties
  warning  HS_DESCRIPTION     invoice line 1: 'LED bulb A60 9W' usually classifies in chapter 85/94, not 61
```

```python
from tradedoc import audit, load_shipment

report = audit(load_shipment("shipment.json"))
if report.decision != "hold":
    submit(report.declaration)      # your customs / ERP API call
```

## Decisions

| Decision | Meaning | Exit code |
| --- | --- | --- |
| `clear` | No discrepancies. Declaration drafted. | 0 |
| `review` | Only warnings, or the agent corrected arithmetic. Declaration drafted from the corrected values. | 0 |
| `hold` | At least one error a person must resolve. No declaration. | 2 |

## Checks

| Area | Codes |
| --- | --- |
| Completeness | `DOC_MISSING`, `FIELD_MISSING`, `LINE_INCOMPLETE` |
| Invoice arithmetic (auto-fixed) | `LINE_AMOUNT`, `INVOICE_TOTAL`, `LINE_NONPOSITIVE` |
| Invoice vs packing list | `QUANTITY_MISMATCH`, `SKU_NOT_PACKED`, `SKU_NOT_INVOICED`, `INVOICE_REFERENCE` |
| Weights and packages | `NET_OVER_GROSS`, `WEIGHT_TOTAL` (auto-fixed), `BL_WEIGHT` (1% tolerance), `PACKAGE_COUNT` |
| Parties | `PARTY_MISMATCH`, `PARTY_SPELLING` (legal suffixes ignored, "TO ORDER" B/L accepted) |
| Classification | `HS_MISSING`, `HS_FORMAT`, `HS_CHAPTER`, `HS_DESCRIPTION`, `HS_NOT_TEXT` |
| Terms | `INCOTERM`, `INCOTERM_MODE`, `CURRENCY`, `ORIGIN`, `DATE_FORMAT`, `DATE_GAP` |

## Input

One JSON file with `invoice`, `packing_list` and `bill_of_lading` objects (see
`examples/clean_shipment.json`), or a directory with one file per document. Non-JSON
files go through an extractor; the built-in one reads `Label: value` lines and a
pipe-delimited item table. To use scanned PDFs, pass your own:

```python
shipment = load_shipment("inbox/shipment-41", extractor=my_ocr_llm_extractor)
```

## Limits

- The HS check compares the chapter against keywords in the description. It catches
  gross misclassification, not a wrong subheading, and the keyword table in
  `tradedoc/reference.py` is a small starter set.
- Currency and country lists are partial; extend them in the same file.
- No tariff, licence or sanctions screening.

## Test

```bash
pytest -q
```

MIT licence.
