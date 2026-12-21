"""Print everything needed to place (or relink) a lexa-parts part with Konnect.

  python tools/place_part.py "<Part ID>"            one part, JSON
  python tools/place_part.py --find <words...>     search Part IDs/descriptions/MPNs

The JSON gives:
  lib_id     symbol to place with add_schematic_component (or replace_component)
  footprint  for edit_schematic_component(footprint=...)
  value      for edit_schematic_component(value=...)
  datasheet  for edit_schematic_component(datasheet=...)
  fields     custom fields for edit_schematic_component(fields=...)
  dnp_hint   true when the row is excluded from the BOM

The CSVs in database/ are the source of truth. Distributor columns (LCSC,
MPN_Check, ALT_Check) are never written into a schematic.
"""
import csv
import json
import sys
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "database"
SKIP = {"Part ID", "Value", "Symbol", "Footprint", "Datasheet", "Keywords", "Exclude_BOM",
        "Exclude_Board", "LCSC", "MPN_Check", "ALT_Check", "Notes"}
FIELD_ORDER = ["MFG", "MPN", "ALT_MFG_1", "ALT_MPN_1", "ALT_MFG_2", "ALT_MPN_2"]


def tables():
    for f in sorted(DB.glob("*.csv")):
        if f.name.endswith(".extra.csv"):
            continue
        yield f


def rows():
    alts = {}
    alt_file = DB / "overlays" / "alternates.csv"
    if alt_file.exists():
        for a in csv.DictReader(alt_file.open(encoding="utf-8-sig", newline="")):
            alts.setdefault(a["Part ID"], []).append(a)
    for f in tables():
        files = [f] + ([f.with_suffix(".extra.csv")] if f.with_suffix(".extra.csv").exists() else [])
        for path in files:
            for r in csv.DictReader(path.open(encoding="utf-8-sig", newline="")):
                r["_table"] = f.stem
                r["_alts"] = alts.get(r["Part ID"], [])
                yield r


def placement(r):
    fields = {}
    for k in FIELD_ORDER:
        if r.get(k):
            fields[k] = r[k]
    for i, a in enumerate(r["_alts"], start=2):
        fields[f"ALT_MFG_{i}"] = a["MFG"]
        fields[f"ALT_MPN_{i}"] = a["MPN"]
    for k, v in r.items():
        if k.startswith("_") or k in SKIP or k in fields or k.startswith("ALT_") or not v:
            continue
        fields[k] = v
    fields["Part ID"] = r["Part ID"]
    return {"part_id": r["Part ID"], "table": r["_table"], "lib_id": r["Symbol"],
            "footprint": r["Footprint"], "value": r["Value"], "datasheet": r.get("Datasheet", ""),
            "fields": fields, "dnp_hint": r.get("Exclude_BOM") == "1",
            "notes": r.get("Notes", "")}


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if not argv:
        sys.exit(__doc__)
    if argv[0] == "--find":
        words = [w.lower() for w in argv[1:]]
        for r in rows():
            hay = " ".join([r["Part ID"], r.get("Description", ""), r.get("MPN", ""), r.get("ALT_MPN_1", "")]).lower()
            if all(w in hay for w in words):
                print(f'{r["_table"]:10s} {r["Part ID"]:45s} {r.get("MPN", "")}')
        return
    want = argv[0].strip().lower()
    hits = [r for r in rows() if r["Part ID"].lower() == want]
    if not hits:
        sys.exit(f"no part with Part ID {argv[0]!r}; try --find")
    print(json.dumps(placement(hits[0]), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
