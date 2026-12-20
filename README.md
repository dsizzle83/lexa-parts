# lexa-parts

Personal KiCad component library with BOM-ready metadata.

## Layout
- `Lexa_Parts.kicad_dbl` KiCad database library config: which tables are exposed and which fields are shown
- `database/`    one CSV per table (`RES_0603.csv`, ...). **These are the source of truth.**
- `tools/gen_resistors.py` generates the resistor tables (see below)
- `tools/build_db.py` builds `lexa-parts.sqlite` from the CSVs (the .sqlite is not tracked)
- `symbols/`     `.kicad_sym` files for parts that need their own symbol (ICs, connectors)
- `footprints/`  `.pretty` folders of `.kicad_mod` files
- `3dmodels/`    `.step` models referenced by footprints
- `docs/`        conventions (see `docs/part-conventions.md`)

## How the database library works
Generic parts (resistors, capacitors, ...) are rows in a CSV, not separate symbols. Each row
points at an existing symbol (e.g. `Device:R_US`) and footprint, and carries the BOM fields
(MFG, MPN, alternates, ratings). Placing a part from the `Lexa_Parts` library in KiCad copies
all of those fields onto the schematic symbol.

## Setup (once per machine)
1. Clone this repo.
2. Run `python tools/build_db.py` to create `lexa-parts.sqlite`.
3. Install the SQLite3 ODBC driver (http://www.ch-werner.de/sqliteodbc/) if it is not already present.
4. In KiCad: Preferences > Manage Symbol Libraries, add `Lexa_Parts.kicad_dbl` with **Library Format = Database**.

## Regenerating the resistor tables
`python tools/gen_resistors.py <path-to-jlcpcb.db>` rewrites `database/RES_*.csv` from a JLCPCB
catalog snapshot (Konnect's `download_jlcpcb_database` creates one), then run `build_db.py`.

## Adding a part
1. Add a row to the right CSV in `database/` (follow `docs/part-conventions.md`).
2. Run `python tools/build_db.py`. Close KiCad first if it reports the database is locked.
3. Commit the CSV.

Placed parts do not update automatically when a row changes; use
Tools > Update Symbols from Library in the schematic editor.
