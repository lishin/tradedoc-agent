"""Command line: `tradedoc audit <shipment.json | directory>`."""
from __future__ import annotations

import argparse
import json
import sys

from .agent import HOLD, audit
from .extract import load_shipment

EXIT_CODES = {"clear": 0, "review": 0, "hold": 2}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tradedoc", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("audit", help="cross-check a shipment document set")
    p.add_argument("shipment", help="JSON file, or directory with invoice.*, packing_list.*, bill_of_lading.*")
    p.add_argument("--no-fix", action="store_true", help="report arithmetic errors instead of correcting them")
    p.add_argument("--json", action="store_true", help="machine-readable report on stdout")
    p.add_argument("--declaration", metavar="PATH", help="write the draft declaration when not on hold")
    args = parser.parse_args(argv)

    try:
        shipment = load_shipment(args.shipment)
    except (OSError, ValueError) as exc:
        print(f"tradedoc: {exc}", file=sys.stderr)
        return 1
    report = audit(shipment, auto_fix=not args.no_fix)

    if args.json:
        json.dump(report.to_dict(), sys.stdout, indent=2, ensure_ascii=False)
        print()
    else:
        print(f"decision: {report.decision.upper()}")
        for f in report.fixes_applied:
            print(f"  fixed    {f.code:<18} {f.path}: {f.actual} -> {f.expected}")
        for f in report.findings:
            detail = f"  (expected {f.expected!r}, got {f.actual!r})" if f.expected is not None else ""
            print(f"  {f.severity:<8} {f.code:<18} {f.message}{detail}")
        if not report.findings and not report.fixes_applied:
            print("  no discrepancies")
    if args.declaration and report.decision != HOLD:
        with open(args.declaration, "w") as fh:
            json.dump(report.declaration, fh, indent=2, ensure_ascii=False)
        if not args.json:
            print(f"draft declaration written to {args.declaration}")
    return EXIT_CODES[report.decision]


if __name__ == "__main__":
    raise SystemExit(main())
