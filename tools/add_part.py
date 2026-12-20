"""Add a part to a table, with checks.

Generated tables (RES_/CAP_ chip sizes, rewritten by gen_resistors.py / gen_capacitors.py) get
hand-added rows in database/<TABLE>.extra.csv, so a re-generate keeps them. Every other table is
curated by hand and the row is appended to database/<TABLE>.csv itself.

  python tools/add_part.py RES_0603 "Part ID=RES 2.2R 5% 1/10W 0603" "MPN=..." ...
  python tools/add_part.py RES_0603 --json row.json
  python tools/add_part.py --tables            (list tables and their columns)

Checks before writing:
  - the table exists (database/<TABLE>.csv)
  - every column named exists in that table; columns left out are written empty
  - Part ID is filled in, and MPN too unless the part is kept out of the BOM (Exclude_BOM=1)
  - the Part ID is not already used in that table (generated or extra rows)
  - the MPN is not already in any table (as MPN or ALT_MPN_*), so a part is not added twice
Nothing is written if any check fails. Run tools/build_db.py afterwards.
"""
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "database"
KEY = "Part ID"
# tables written by the generators; hand-added rows for them go to <TABLE>.extra.csv
GENERATED = re.compile(r"^(RES|CAP)_(0201|0402|0603|0805|1206|1210)$")


def read(path):
    if not path.exists():
        return None, []
    with path.open(newline="", encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def generated_tables():
    return sorted(p for p in DB.glob("*.csv") if p.name.count(".") == 1)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    if args[0] == "--tables":
        for p in generated_tables():
            print(f"{p.stem}: {', '.join(read(p)[0])}")
        return

    table, rest = args[0], args[1:]
    # exact (case-sensitive) table name only: Windows would otherwise open RES_0603.csv for
    # "res_0603" and the generated-table check below would miss it
    if table not in {p.stem for p in generated_tables()}:
        sys.exit(f"no table {table!r}; see --tables")
    gen = DB / f"{table}.csv"
    extra = DB / f"{table}.extra.csv"
    header, gen_rows = read(gen)
    if header is None:
        sys.exit(f"no table {table!r}; see --tables")

    if rest[:1] == ["--json"]:
        if len(rest) < 2:
            sys.exit("--json needs a file path")
        raw = json.loads(Path(rest[1]).read_text(encoding="utf-8"))
        row = {str(k).strip(): "" if v is None else str(v).strip() for k, v in raw.items()}
    else:
        row = {}
        for kv in rest:
            if "=" not in kv:
                sys.exit(f"expected Column=Value, got {kv!r}")
            k, v = kv.split("=", 1)
            row[k.strip()] = v.strip()

    unknown = [k for k in row if k not in header]
    if unknown:
        sys.exit(f"unknown column(s) for {table}: {unknown}; columns are {header}")
    for col in ("Exclude_BOM", "Exclude_Board"):
        if row.get(col, "") not in ("", "0", "1"):
            sys.exit(f"{col} must be 0, 1 or empty, got {row[col]!r}")
    if not row.get(KEY):
        sys.exit(f"'{KEY}' is required")
    if not row.get("MPN") and row.get("Exclude_BOM") != "1":
        sys.exit("'MPN' is required (unless Exclude_BOM=1)")
    if not GENERATED.match(table):
        extra = gen  # curated table: append to <TABLE>.csv

    extra_header, extra_rows = read(extra) if extra != gen else (header, [])
    if extra_header is not None and extra_header != header:
        sys.exit(f"{extra.name} columns differ from {gen.name} (the generator changed its columns). "
                 f"Update {extra.name}'s header and rows to match before adding parts.")
    if any(r[KEY].strip().casefold() == row[KEY].casefold() for r in gen_rows + extra_rows):
        sys.exit(f"{table} already has Part ID {row[KEY]!r}")

    mpn = row.get("MPN", "")
    for p in (DB.glob("*.csv") if mpn else []):
        _, rows = read(p)
        for r in rows:
            for col, val in r.items():
                if (col == "MPN" or col.startswith("ALT_MPN")) and \
                        (val or "").strip().casefold() == mpn.casefold():
                    sys.exit(f"MPN {mpn} is already in {p.name} as {col} of {r[KEY]!r}")

    new_file = not extra.exists() or extra.stat().st_size == 0
    with extra.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        if new_file:
            w.writeheader()
        w.writerow({c: row.get(c, "") for c in header})
    print(f"added {row[KEY]!r} to {extra.name}")


if __name__ == "__main__":
    main()
