"""Command-line interface: parse, apply to a copy of the store, save only on success."""
import argparse
import copy
import json
import sys

from stockroom import __version__, importer, model, quantities, reports, store
from stockroom.errors import StockError

EXIT_OK, EXIT_ERROR = 0, 1


def positive_int(text):
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("must be a whole number of at least 1")
    return int(text)


def build_parser():
    p = argparse.ArgumentParser(prog="stockroom", description="Workshop inventory")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--store", default="stockroom.json", help="JSON data file (default: stockroom.json)")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("add", help="register an item")
    a.add_argument("sku"), a.add_argument("name")
    a.add_argument("--unit", required=True, choices=quantities.UNITS)
    a.add_argument("--reorder-level", default="0")
    a.add_argument("--reorder-qty")
    r = sub.add_parser("receive", help="add stock at a location")
    r.add_argument("sku"), r.add_argument("qty"), r.add_argument("location"), r.add_argument("--ref")
    i = sub.add_parser("issue", help="remove stock")
    i.add_argument("sku"), i.add_argument("qty"), i.add_argument("--from", dest="source"), i.add_argument("--ref")
    m = sub.add_parser("move", help="move stock between locations")
    for name in ("sku", "qty", "source", "target"):
        m.add_argument(name)
    m.add_argument("--ref")
    c = sub.add_parser("count", help="stocktake one location")
    c.add_argument("sku"), c.add_argument("location"), c.add_argument("qty"), c.add_argument("--ref")
    ls = sub.add_parser("list", help="list items")
    ls.add_argument("--json", action="store_true")
    sub.add_parser("low", help="reorder report")
    im = sub.add_parser("import-receipts", help="import a receipts CSV")
    im.add_argument("file")
    h = sub.add_parser("history", help="movement log of one item")
    h.add_argument("sku"), h.add_argument("--limit", type=positive_int)
    return p


def run(args, data):
    """Apply the command to ``data``; return (lines to print, whether the store changed)."""
    show = quantities.show
    if args.command == "add":
        model.add(data, args.sku, args.name, args.unit, args.reorder_level, args.reorder_qty)
        return [f"added {args.sku}"], True
    if args.command == "receive":
        it, q = model.receive(data, args.sku, args.qty, args.location, args.ref)
        return [f"received {show(q, it['unit'])} {it['unit']} of {args.sku} at {args.location}"], True
    if args.command == "issue":
        it, q = model.issue(data, args.sku, args.qty, args.source, args.ref)
        return [f"issued {show(q, it['unit'])} {it['unit']} of {args.sku}"], True
    if args.command == "move":
        it, q = model.move(data, args.sku, args.qty, args.source, args.target, args.ref)
        return [f"moved {show(q, it['unit'])} {it['unit']} of {args.sku} from {args.source} to {args.target}"], True
    if args.command == "count":
        it, q = model.count(data, args.sku, args.location, args.qty, args.ref)
        return [f"counted {args.sku} at {args.location}: {show(q, it['unit'])} {it['unit']}"], True
    if args.command == "list":
        if args.json:
            return [json.dumps(reports.list_json(data))], False
        return reports.list_lines(data), False
    if args.command == "low":
        return reports.low_lines(data) or ["no items below reorder level"], False
    if args.command == "import-receipts":
        return [f"imported {importer.import_receipts(data, args.file)} receipts"], True
    if args.command == "history":
        it, entries = model.history(data, args.sku, args.limit)
        unit = it["unit"]
        lines = []
        for e in entries:
            qty = quantities.show_signed(e["qty"], unit) if e["action"] == "count" else show(e["qty"], unit)
            lines.append(f"{e['seq']} {e['action']} {qty} {e['location']} {e['ref'] or '-'}")
        return lines, False
    raise AssertionError(args.command)


def main(argv=None, out=None, err=None):
    out, err = out or sys.stdout, err or sys.stderr
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:
        return int(e.code or 0)
    try:
        original = store.load(args.store)
        data = copy.deepcopy(original)
        lines, changed = run(args, data)
        if changed:
            store.save(args.store, data)
    except StockError as e:
        print(f"error: {e}", file=err)
        return EXIT_ERROR
    for line in lines:
        out.write(line + "\n")
    return EXIT_OK
