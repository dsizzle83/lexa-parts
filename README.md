# lexa-parts

Personal KiCad component library with BOM-ready metadata.

| Library | Parts | Primary | Alternate |
|---|---|---|---|
| `RES 0201` to `RES 1210` | 4,800 (E24+E96, 0R to 10M) | Yageo RC 1% | Stackpole RMCF 1% |
| `CAP 0201` to `CAP 1210` | 2,876 (C0G, X5R, X7R) | Yageo CC | Samsung CL / Murata GRM / others |
| `RES AXIAL`, `RES 1216` | through-hole and shunt resistors | hand-curated | |
| `CAP SMD`, `CAP THT` | electrolytics, supercaps | hand-curated | |
| `THERM` `POT` `IND` `FB` `XFMR` `DIODE` `TVS` `LED` `FET` `BJT` `IC` `XTAL` `CONN` `SW` `RLY` `FUSE` `MISC` `MECH` | a few starter parts each | hand-curated | |

Not every MPN is confirmed: the `MPN_Check` and `ALT_Check` columns in the CSVs say which were
found in the JLCPCB catalog and which only follow the maker's part-number pattern (most
Stackpole alternates, and Yageo 0201/1210 resistors). See `docs/part-conventions.md`.

## Layout
- `Lexa_Parts.kicad_dbl` KiCad database library config (written by `tools/gen_dbl.py`)
- `database/RES_<case>.csv`, `database/CAP_<case>.csv` generated chip resistor/MLCC rows. **Do not hand-edit.**
- `database/<TABLE>.extra.csv` hand-added rows for a generated table (kept when tables are regenerated)
- `database/<CLASS>.csv` (IC, CONN, ...) and `RES_AXIAL`, `CAP_THT` ... hand-curated tables, edited directly
- `tools/gen_resistors.py`, `tools/gen_capacitors.py` generate the tables from a JLCPCB catalog snapshot
- `tools/gen_dbl.py` writes the `.kicad_dbl` (libraries and visible fields)
- `tools/build_db.py` builds `lexa-parts.sqlite` from the CSVs (the .sqlite is not tracked)
- `tools/catalog.py` looks parts up in the catalog snapshot
- `tools/add_part.py` adds one hand-added part, with duplicate checks
- `claude-skill/lexa-parts/SKILL.md` the Claude Code skill for adding parts
- `symbols/Lexa_Symbols.kicad_sym`, `footprints/Lexa_Footprints.pretty` for parts that need their
  own symbol or footprint (`3dmodels/` holds their vendor 3D models and is not committed)
- `database/overlays/alternates.csv` extra alternates (Part ID, MFG, MPN, Source, Notes) for any
  table, including generated ones; `build_db.py` puts them in ALT_MFG_2/ALT_MPN_2 and ALT_MFG_3/ALT_MPN_3
- `tools/check_parts.py` checks every row's symbol/footprint exists, pins match pads, and that
  rows use Lexa_Symbols / Lexa_Footprints
- `tools/place_part.py` prints what an AI (or script) needs to place a part with Konnect
- `tools/fp_payload.py`, `tools/sym_payload.py` turn a stock KiCad footprint/symbol into Konnect
  calls (to copy it into the Lexa libraries) and compare a copy with its source
- `tools/step_info.py` reads a vendor STEP model's bounding boxes and pin tips, to set its offset
  and rotation on a footprint (vendor models live in the uncommitted `3dmodels/` folder)
- `docs/part-conventions.md` naming and field rules

## How the database library works
Generic parts are rows in a CSV, not separate symbols. Each row points at a symbol in
`Lexa_Symbols` (e.g. `Lexa_Symbols:R_US`, `Lexa_Symbols:C`) and a footprint in `Lexa_Footprints`,
and carries the BOM fields (MFG, MPN, alternates, ratings). The repo does not depend on the
KiCad standard library: every symbol and footprint the rows use was copied into the Lexa
libraries (through Konnect) and checked against its source. Nothing points at the KiCad
library. Where Konnect cannot write a feature: a per-pad solder mask margin can be reproduced
with unnumbered `F.Mask`-only aperture pads 2×margin larger than the copper pad (done for
`Nordic_nRF9151-LAxx_LGA-80-33EP_12.1x11.1mm_P0.5mm`); footprints with slot drills or keep-out
zones (`USB_C_Receptacle_HRO_TYPE-C-31-M-12`, `SW_SPST_SKQG_WithoutStem`) were saved into
Lexa_Footprints from KiCad's own Footprint Editor (open the stock footprint, File → Save As).
 Placing a part from `Lexa_Parts` copies those fields onto the schematic.
The CSVs also hold library-only records (LCSC, MPN_Check, ALT_Check) that are deliberately
not mapped to KiCad fields, so they never appear on a part or in a BOM.

## Setup (once per machine)
1. Clone this repo.
2. Run `python tools/build_db.py` to create `lexa-parts.sqlite`.
3. Install the SQLite3 ODBC driver (http://www.ch-werner.de/sqliteodbc/) if it is not already present.
4. In KiCad: Preferences > Manage Symbol Libraries, add `Lexa_Parts.kicad_dbl` with **Library Format = Database**,
   and `symbols/Lexa_Symbols.kicad_sym` as `Lexa_Symbols`; in Manage Footprint Libraries add
   `footprints/Lexa_Footprints.pretty` as `Lexa_Footprints`.
5. Optional: copy `claude-skill/lexa-parts` to `~/.claude/skills/` for the Claude Code skill.

## Regenerating tables
```
python tools/gen_resistors.py <path-to-jlcpcb.db>
python tools/gen_capacitors.py <path-to-jlcpcb.db>
python tools/gen_dbl.py
python tools/build_db.py
```
The catalog is the SQLite file Konnect's `download_jlcpcb_database` creates.

## Placing parts from a script or AI (Konnect)
KiCad's database library is only readable from the KiCad GUI. Tools that edit schematic
files (Konnect MCP) place the row's real symbol and apply the row's data:
```
python tools/place_part.py --find 10K 0402        # search
python tools/place_part.py "RES 10K 1% 1/16W 0402"  # JSON: lib_id, footprint, value, fields
```
then `add_schematic_component(lib_id=...)` (or `replace_component` to relink an existing
part) and `edit_schematic_component(footprint=..., value=..., fields=...)`. The result is the
same part a GUI placement from `lexa-parts` gives.

## Adding a single part
```
python tools/catalog.py mpn <MPN>
python tools/add_part.py <TABLE> "Part ID=..." "MPN=..." ...
python tools/build_db.py
```
Close KiCad first if `build_db.py` reports the database is locked. Placed parts do not update
automatically when a row changes; use Tools > Update Symbols from Library in the schematic editor.
