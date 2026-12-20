# lexa-parts

Personal KiCad component library with BOM-ready metadata.

| Library | Parts | Primary | Alternate |
|---|---|---|---|
| `RES 0201` to `RES 1210` | 4,800 (E24+E96, 0R to 10M) | Yageo RC 1% | Stackpole RMCF 1% |
| `CAP 0201` to `CAP 1210` | 2,876 (C0G, X5R, X7R) | Yageo CC | Samsung CL / Murata GRM / others |

Not every MPN is confirmed: the `MPN_Check` and `ALT_Check` columns in the CSVs say which were
found in the JLCPCB catalog and which only follow the maker's part-number pattern (most
Stackpole alternates, and Yageo 0201/1210 resistors). See `docs/part-conventions.md`.

## Layout
- `Lexa_Parts.kicad_dbl` KiCad database library config (written by `tools/gen_dbl.py`)
- `database/<TABLE>.csv` generated rows, one table per family and case. **Do not hand-edit.**
- `database/<TABLE>.extra.csv` hand-added rows for that table (kept when tables are regenerated)
- `tools/gen_resistors.py`, `tools/gen_capacitors.py` generate the tables from a JLCPCB catalog snapshot
- `tools/gen_dbl.py` writes the `.kicad_dbl` (libraries and visible fields)
- `tools/build_db.py` builds `lexa-parts.sqlite` from the CSVs (the .sqlite is not tracked)
- `tools/catalog.py` looks parts up in the catalog snapshot
- `tools/add_part.py` adds one hand-added part, with duplicate checks
- `claude-skill/lexa-parts/SKILL.md` the Claude Code skill for adding parts
- `symbols/`, `footprints/`, `3dmodels/` for parts that need their own symbol or footprint
- `docs/part-conventions.md` naming and field rules

## How the database library works
Generic parts are rows in a CSV, not separate symbols. Each row points at a stock KiCad symbol
(`Device:R_US`, `Device:C`) and footprint, and carries the BOM fields (MFG, MPN,
alternates, ratings). Placing a part from `Lexa_Parts` copies those fields onto the schematic.
The CSVs also hold library-only records (LCSC, MPN_Check, ALT_Check) that are deliberately
not mapped to KiCad fields, so they never appear on a part or in a BOM.

## Setup (once per machine)
1. Clone this repo.
2. Run `python tools/build_db.py` to create `lexa-parts.sqlite`.
3. Install the SQLite3 ODBC driver (http://www.ch-werner.de/sqliteodbc/) if it is not already present.
4. In KiCad: Preferences > Manage Symbol Libraries, add `Lexa_Parts.kicad_dbl` with **Library Format = Database**.
5. Optional: copy `claude-skill/lexa-parts` to `~/.claude/skills/` for the Claude Code skill.

## Regenerating tables
```
python tools/gen_resistors.py <path-to-jlcpcb.db>
python tools/gen_capacitors.py <path-to-jlcpcb.db>
python tools/gen_dbl.py
python tools/build_db.py
```
The catalog is the SQLite file Konnect's `download_jlcpcb_database` creates.

## Adding a single part
```
python tools/catalog.py mpn <MPN>
python tools/add_part.py <TABLE> "Part ID=..." "MPN=..." ...
python tools/build_db.py
```
Close KiCad first if `build_db.py` reports the database is locked. Placed parts do not update
automatically when a row changes; use Tools > Update Symbols from Library in the schematic editor.
