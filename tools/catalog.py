"""Look parts up in the local JLCPCB catalog snapshot (read-only).

  python tools/catalog.py mpn RC0603FR-073K3L CL10B104KB8NNNC
  python tools/catalog.py search 0603 X7R 100nF 50V [--limit 20]
  python tools/catalog.py info

The catalog is the SQLite file Konnect's download_jlcpcb_database creates, by default
%APPDATA%/konnect/jlcpcb.db. Set LEXA_CATALOG to use another path.
Output is JSON, one object per part.
"""
import json
import os
import sqlite3
import sys
from pathlib import Path

DEFAULT = Path(os.environ.get("APPDATA", "")) / "konnect" / "jlcpcb.db"
COLS = ["LCSC", "MFR_Part", "Manufacturer", "Package", "Library_Type", "Description",
        "Stock", "Price", "Datasheet"]


def connect():
    path = Path(os.environ.get("LEXA_CATALOG", DEFAULT))
    if not path.exists():
        sys.exit(f"catalog not found at {path}; run Konnect's download_jlcpcb_database")
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def emit(rows):
    for r in rows:
        print(json.dumps(dict(zip(COLS, r)), ensure_ascii=False))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    db = connect()
    cmd, args = sys.argv[1], sys.argv[2:]
    sel = "select " + ", ".join(COLS) + " from components "
    if cmd == "info":
        print(json.dumps(dict(db.execute("select key, value from meta").fetchall())))
    elif cmd == "mpn":
        for mpn in args:
            rows = db.execute(sel + "where MFR_Part = ? order by Stock desc", (mpn,)).fetchall()
            if rows:
                emit(rows)
            else:
                print(json.dumps({"MFR_Part": mpn, "found": False}))
    elif cmd == "search":
        limit = 20
        if "--limit" in args:
            i = args.index("--limit")
            limit = int(args[i + 1])
            args = args[:i] + args[i + 2:]
        hay = "(LCSC || ' ' || MFR_Part || ' ' || Package || ' ' || Manufacturer || ' ' || Description)"
        where = " and ".join(f"{hay} like ?" for _ in args) or "1"
        rows = db.execute(sel + f"where {where} order by Stock desc limit ?",
                          [f"%{a}%" for a in args] + [limit]).fetchall()
        emit(rows)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
