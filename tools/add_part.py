"""Append a hand-added part to database/<TABLE>.extra.csv, with checks.

  python tools/add_part.py RES_0603 "Part ID=RES 2.2R 5% 1/10W 0603" "MPN=..." ...
  python tools/add_part.py RES_0603 --json row.json
  python tools/add_part.py --tables            (list tables and their columns)

Checks before writing:
  - the table exists (database/<TABLE>.csv)
  - every column named exists in that table; columns left out are written empty
  - Part ID and MPN are filled in
  - the Part ID is not already used in that table (generated or extra rows)
  - the MPN is not already in any table (as MPN or ALT_MPN_*), so a part is not added twice
Nothing is written if any check fails. Run tools/build_db.py afterwards.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "database"
KEY = "Part ID"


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
    gen = DB / f"{table}.csv"
    extra = DB / f"{table}.extra.csv"
    header, gen_rows = read(gen)
    if header is None:
        sys.exit(f"no table {table!r}; see --tables")

    if rest[:1] == ["--json"]:
        if len(rest) < 2:
            sys.exit("--json needs a file path")
        row = json.loads(Path(rest[1]).read_text(encoding="utf-8"))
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
    for need in (KEY, "MPN"):
        if not row.get(need):
            sys.exit(f"'{need}' is required")

    extra_header, extra_rows = read(extra)
    if extra_header is not None and extra_header != header:
        sys.exit(f"{extra.name} columns differ from {gen.name} (the generator changed its columns). "
                 f"Update {extra.name}'s header and rows to match before adding parts.")
    if any(r[KEY] == row[KEY] for r in gen_rows + extra_rows):
        sys.exit(f"{table} already has Part ID {row[KEY]!r}")

    mpn = row["MPN"]
    for p in DB.glob("*.csv"):
        _, rows = read(p)
        for r in rows:
            for col, val in r.items():
                if val == mpn and (col == "MPN" or col.startswith("ALT_MPN")):
                    sys.exit(f"MPN {mpn} is already in {p.name} as {col} of {r[KEY]!r}")

    new_file = not extra.exists()
    with extra.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        if new_file:
            w.writeheader()
        w.writerow({c: row.get(c, "") for c in header})
    print(f"added {row[KEY]!r} to {extra.name}")


if __name__ == "__main__":
    main()
