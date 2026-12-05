"""Loading shipment document sets from JSON, or from plain-text exports."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

DOC_KINDS = ("invoice", "packing_list", "bill_of_lading")

# A callable that turns raw document text into the dict schema used by the rules.
# Plug an OCR + LLM extractor in here; `parse_text_document` is the offline default.
Extractor = Callable[[str], dict[str, Any]]

_NUMBER = re.compile(r"^-?\d{1,3}(,\d{3})*(\.\d+)?$|^-?\d+(\.\d+)?$")


def _coerce(value: str) -> Any:
    value = value.strip()
    if _NUMBER.match(value):
        number = float(value.replace(",", ""))
        return int(number) if number.is_integer() and "." not in value else number
    return value


def _key(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")


def parse_text_document(text: str) -> dict[str, Any]:
    """Parse `Label: value` header lines and one pipe-delimited item table.

    Example::

        Number: INV-1
        Currency: USD
        sku | description | quantity | unit_price | amount
        A1  | LED lamp    | 100      | 2.50       | 250.00
    """
    doc: dict[str, Any] = {}
    header: list[str] | None = None
    items: list[dict[str, Any]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or set(line) <= set("-=+| "):
            continue
        if "|" in line:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if header is None:
                header = [_key(c) for c in cells]
            elif len(cells) == len(header):
                # HS codes and SKUs stay strings so leading zeros survive.
                items.append(
                    {h: (c if h in ("hs_code", "sku") else _coerce(c)) for h, c in zip(header, cells)}
                )
            else:
                raise ValueError(f"row has {len(cells)} cells, header has {len(header)}: {line!r}")
        elif ":" in line:
            label, _, value = line.partition(":")
            doc[_key(label)] = _coerce(value)
    if items:
        doc["items"] = items
    return doc


def load_shipment(path: str | Path, extractor: Extractor = parse_text_document) -> dict[str, Any]:
    """Load a shipment from one JSON file, or a directory with one file per document.

    In a directory, files are named ``invoice.*``, ``packing_list.*`` and
    ``bill_of_lading.*``; ``.json`` is read directly, anything else goes through
    ``extractor``.
    """
    path = Path(path)
    if path.is_file():
        with open(path) as fh:
            return json.load(fh)
    shipment: dict[str, Any] = {}
    for kind in DOC_KINDS:
        for file in sorted(path.glob(f"{kind}.*")):
            text = file.read_text()
            shipment[kind] = json.loads(text) if file.suffix == ".json" else extractor(text)
            break
    if not shipment:
        raise FileNotFoundError(f"no invoice/packing_list/bill_of_lading files in {path}")
    return shipment
