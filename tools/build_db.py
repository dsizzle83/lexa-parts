"""Build lexa-parts.sqlite from the CSV files in database/.

Each table is built from:
  database/<Table>.csv         generated rows (rewritten by the gen_*.py scripts)
  database/<Table>.extra.csv   hand-added rows (never touched by a generator), optional
Both must have the same columns.
  database/overlays/alternates.csv   extra alternates (Part ID, MFG, MPN, Source, Notes) for
                                     any table; they fill ALT_MFG_2/ALT_MPN_2 and ALT_MFG_3/
                                     ALT_MPN_3, which every table gets. Every column is TEXT except Exclude_* (INTEGER 0/1, empty
means 0); "Part ID" is the key and must be unique across both files.

The CSVs are the source of truth (tracked in git); the .sqlite is a build output.

Usage:  python tools/build_db.py
"""
import csv
import os
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = ROOT / "database"
OUT = ROOT / "lexa-parts.sqlite"
TMP = OUT.with_suffix(".sqlite.tmp")
KEY = "Part ID"
ALT_FILE = CSV_DIR / "overlays" / "alternates.csv"
ALT_SLOTS = (2, 3)  # overlay alternates land in ALT_MFG_n / ALT_MPN_n for these n


def read_alternates():
    """Part ID -> [(MFG, MPN), ...] from the overlay file, in file order."""
    alts = defaultdict(list)
    if ALT_FILE.exists():
        with ALT_FILE.open(newline="", encoding="utf-8-sig") as f:
            for n, r in enumerate(csv.DictReader(f), start=2):
                if not (r.get(KEY) or "").strip():
                    continue
                if not r.get("MFG", "").strip() or not r.get("MPN", "").strip():
                    sys.exit(f"{ALT_FILE.name} line {n}: MFG and MPN are required")
                alts[r[KEY]].append((r["MFG"].strip(), r["MPN"].strip()))
    for pid, lst in alts.items():
        if len(lst) > len(ALT_SLOTS):
            sys.exit(f"{ALT_FILE.name}: {pid!r} has {len(lst)} alternates; at most {len(ALT_SLOTS)}")
    return alts


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = [(n, r) for n, r in enumerate(reader, start=2) if any(c.strip() for c in r)]
    return header, rows


def load_table(conn, table, paths, alts):
    header = None
    rows, seen = [], {}
    for path in paths:
        h, file_rows = read_csv(path)
        if header is None:
            header = h
            if KEY not in header:
                sys.exit(f"{path.name}: missing '{KEY}' column")
        elif h != header:
            sys.exit(f"{path.name}: columns differ from {paths[0].name}")
        k = header.index(KEY)
        for n, r in file_rows:
            where = f"{path.name} line {n}"
            if len(r) != len(header):
                sys.exit(f"{where}: {len(r)} columns, expected {len(header)}")
            if not r[k].strip():
                sys.exit(f"{where}: empty '{KEY}'")
            if r[k] in seen:
                sys.exit(f"{where}: duplicate '{KEY}' {r[k]!r} (first in {seen[r[k]]})")
            seen[r[k]] = where
            rows.append(r)

    # overlay alternates
    for n in ALT_SLOTS:
        for c in (f"ALT_MFG_{n}", f"ALT_MPN_{n}"):
            if c in header:
                sys.exit(f"{table}: column {c} is reserved for {ALT_FILE.name}")
    k = header.index(KEY)
    for r in rows:
        got = alts.pop(r[k], [])
        for i, _ in enumerate(ALT_SLOTS):
            r.extend(got[i] if i < len(got) else ("", ""))
    header = header + [c for n in ALT_SLOTS for c in (f"ALT_MFG_{n}", f"ALT_MPN_{n}")]

    # Exclude_* columns feed KiCad's exclude_from_bom/board, which must be numeric 0/1.
    k = header.index(KEY)
    flags = [i for i, c in enumerate(header) if c.startswith("Exclude_")]
    for r in rows:
        for i in flags:
            v = r[i].strip() or "0"
            if v not in ("0", "1"):
                sys.exit(f"{table}: {header[i]} must be 0, 1 or empty, got {r[i]!r} in {r[k]!r}")
            r[i] = int(v)
    cols = ", ".join(f'"{c}" {"INTEGER" if i in flags else "TEXT"}' for i, c in enumerate(header))
    conn.execute(f'CREATE TABLE "{table}" ({cols}, PRIMARY KEY ("{KEY}"))')
    marks = ", ".join("?" for _ in header)
    conn.executemany(f'INSERT INTO "{table}" VALUES ({marks})', rows)
    return len(rows)


def main():
    tables = defaultdict(list)
    for p in sorted(CSV_DIR.glob("*.csv")):
        tables[p.name.split(".")[0]].append(p)
    if not tables:
        sys.exit(f"no CSV files in {CSV_DIR}")
    for table, paths in tables.items():
        # generated file first, so its header is the reference
        paths.sort(key=lambda p: p.name.count("."))
        if paths[0].name != f"{table}.csv":
            sys.exit(f"{paths[0].name} has no matching {table}.csv")

    alts = read_alternates()
    if TMP.exists():
        TMP.unlink()
    conn = sqlite3.connect(TMP)
    try:
        for table, paths in tables.items():
            n = load_table(conn, table, paths, alts)
            extra = " (incl. extras)" if len(paths) > 1 else ""
            print(f"{table}: {n} parts{extra}")
        if alts:
            sys.exit(f"{ALT_FILE.name}: unknown Part ID(s): {sorted(alts)}")
        conn.commit()
    finally:
        conn.close()
    try:
        os.replace(TMP, OUT)
    except PermissionError:
        sys.exit(
            f"Could not replace {OUT.name}: it is locked, probably by KiCad. "
            "Close KiCad (or the symbol chooser) and run again."
        )
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
