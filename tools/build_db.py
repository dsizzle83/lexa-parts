"""Build lexa-parts.sqlite from the CSV files in database/.

Each database/<Table>.csv becomes a table named <Table>; every column is TEXT.
The CSVs are the source of truth (tracked in git); the .sqlite is a build output.

Usage:  python tools/build_db.py
"""
import csv
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = ROOT / "database"
OUT = ROOT / "lexa-parts.sqlite"
TMP = OUT.with_suffix(".sqlite.tmp")
KEY = "Part ID"


def load_table(conn, path):
    table = path.stem
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = [r for r in reader if any(c.strip() for c in r)]

    if KEY not in header:
        sys.exit(f"{path.name}: missing '{KEY}' column")
    k = header.index(KEY)
    seen = set()
    for n, r in enumerate(rows, start=2):
        if len(r) != len(header):
            sys.exit(f"{path.name} line {n}: {len(r)} columns, expected {len(header)}")
        if not r[k].strip():
            sys.exit(f"{path.name} line {n}: empty '{KEY}'")
        if r[k] in seen:
            sys.exit(f"{path.name} line {n}: duplicate '{KEY}' {r[k]!r}")
        seen.add(r[k])

    cols = ", ".join(f'"{c}" TEXT' for c in header)
    conn.execute(f'CREATE TABLE "{table}" ({cols}, PRIMARY KEY ("{KEY}"))')
    marks = ", ".join("?" for _ in header)
    conn.executemany(f'INSERT INTO "{table}" VALUES ({marks})', rows)
    return table, len(rows)


def main():
    csvs = sorted(CSV_DIR.glob("*.csv"))
    if not csvs:
        sys.exit(f"no CSV files in {CSV_DIR}")
    if TMP.exists():
        TMP.unlink()
    conn = sqlite3.connect(TMP)
    try:
        for p in csvs:
            table, n = load_table(conn, p)
            print(f"{table}: {n} parts")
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
