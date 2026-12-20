---
name: lexa-parts
description: Add, find or update parts in the user's Lexa parts library (the lexa-parts GitHub repo at D:\lexa-parts, a KiCad database library). Use when the user asks to add a component or MPN to "my library", "Lexa parts" or "lexa-parts", asks whether a part is in the library, wants an alternate found for a part, or wants a new part category (table) added.
---

# Lexa parts library

The library is a KiCad **database library**: each part is a row in a CSV, built into
SQLite and read by KiCad through ODBC. Parts point at stock KiCad symbols and footprints;
the rows carry the BOM data.

- Repo: `D:\lexa-parts` (GitHub `dsizzle83/lexa-parts`, **public**)
- KiCad library nickname: `Lexa_Parts` (type Database); one sub-library per table,
  e.g. `Lexa_Parts - RES 0603`
- Conventions in full: `docs/part-conventions.md`

## Files and tools (run from `D:\lexa-parts`)

| Path | Role |
|---|---|
| `database/<TABLE>.csv` | Generated rows. **Never edit by hand**: a generator rewrites it. |
| `database/<TABLE>.extra.csv` | Hand-added rows for that table. Survive regeneration. |
| `tools/catalog.py` | Read-only lookup in the JLCPCB catalog snapshot: `mpn <MPN...>`, `search <words...> [--limit N]`, `info`. |
| `tools/add_part.py` | Appends one row to `<TABLE>.extra.csv` after checks (table exists, known columns, Part ID and MPN unique). `--tables` lists tables and columns. |
| `tools/build_db.py` | Builds `lexa-parts.sqlite` from all CSVs. Fails if KiCad holds the file open: ask the user to close KiCad, then rerun. |
| `tools/gen_resistors.py`, `tools/gen_capacitors.py` | Regenerate the RES_/CAP_ tables from a catalog snapshot. |
| `tools/gen_dbl.py` | Writes `Lexa_Parts.kicad_dbl` (libraries and visible fields). Never hand-edit the .kicad_dbl. |

The catalog is `%APPDATA%\konnect\jlcpcb.db` (Konnect's `download_jlcpcb_database`). Check its
date with `catalog.py info`; refresh through Konnect if it is old, and ask before downloading.

## Adding a part

1. **Classify** the part and find its table (`RES_<case>`, `CAP_<case>`, ...). If no table
   fits (a new category, or a case size with no table), stop and propose the new table, its
   Part ID format and fields to the user. Do not invent a category's conventions alone.
2. **Look for it first.** Search the table CSVs (generated and extra) for the MPN and for the
   Part ID it would get. If it is there, tell the user its Part ID and library; add nothing.
3. **Get the facts from the catalog**, not memory: `python tools/catalog.py mpn <MPN>`. Take
   value, tolerance, voltage, power, dielectric and the LCSC number (library record only) from
   the listing. **Datasheet:** only a manufacturer URL, or leave it blank. Never use the
   catalog's lcsc.com / jlcpcb.com datasheet links: the user does not want distributor links
   on parts.
   If the MPN is not in the catalog, say so; write `MPN_Check=unverified` and only proceed if
   the user confirms the specs (from a datasheet they trust).
4. **Find an alternate** from a different maker with the same specs:
   `python tools/catalog.py search <case> <value> <voltage> <dielectric/tolerance>`.
   Search in the **catalog's** notation, not the library's: `3.3kΩ`, `4.7Ω`, `0Ω`, `100nF`,
   `±1%` (a search for `4.7R` or `0R` finds nothing). Searches are substring matches, so
   `3.3k` also hits `33.3kΩ`: read every hit's description and package before using it.
   Prefer an exact match; otherwise an equal-or-better drop-in (same value and case, rating >=,
   tolerance <=), noted as `(higher spec)` in `ALT_Check`. Never leave a passive without an
   alternate without telling the user.
5. **Build the row** with the section's naming rules below and add it:
   `python tools/add_part.py <TABLE> "Part ID=..." "Description=..." ...` (fill every column).
6. `python tools/build_db.py`, then confirm the row reads back.
7. **Commit** locally with a message naming the part. **Ask before pushing**: the repo is public.

Batch requests (a whole family or series) go through a generator script, not row by row.
Write or extend `tools/gen_<family>.py`, report coverage counts, and commit.

## Resistors — FINAL (do not change without the user's explicit approval)

The resistor section is settled. Do not rename parts, change fields, change visibility,
swap the primary or alternate family, or regenerate with different rules unless the user
asks for that specific change.

- **Tables:** `RES_0201`, `RES_0402`, `RES_0603`, `RES_0805`, `RES_1206`, `RES_1210`.
- **Generated content:** every E24 and E96 value from 1R to 10M plus a 0R jumper per case.
  Primary **Yageo RC 1%** (`RC<case>FR-07<code>L`); alternate **Stackpole RMCF 1%**
  (`RMCF<case>FT<code>`, jumper `RMCF<case>ZT0R00`).
- **Part ID:** `RES <value> <tolerance> <power> <case>`, e.g. `RES 3.3K 1% 1/10W 0603`.
  Jumper: `RES 0R JUMPER 1/10W 0603`.
- **Description:** `RES <value> OHM <tolerance> <power> <case>`, e.g. `RES 3.3K OHM 1% 1/10W 0603`;
  `RES 4.7 OHM ...`; jumper `RES 0 OHM JUMPER ...`.
- **Value notation:** `0R`, `4.7R`, `470R`, `3.3K`, `10.2K`, `1M`, `10M` (decimal point, capital K/M).
- **Power by case:** 0201 1/20W, 0402 1/16W, 0603 1/10W, 0805 1/8W, 1206 1/4W, 1210 1/2W.
  Voltage from the catalog (0201 25V, 0402 50V, 0603 75V, 0805 150V, 1206/1210 200V).
- **Columns:** Part ID, Description, Value, Tolerance, Power, Voltage, Case, MFG, MPN, LCSC,
  MPN_Check, ALT_MFG_1, ALT_MPN_1, ALT_Check, Symbol (`Device:R_US`),
  Footprint (`Resistor_SMD:R_<case>_<metric>Metric`), Datasheet, Keywords.
- **Shown on the schematic:** Value, Tolerance, Case. Power, Voltage, MFG, MPN, ALT_MFG_1,
  ALT_MPN_1 and Datasheet are hidden fields.
- **Library records only:** LCSC, MPN_Check and ALT_Check stay in the CSVs but are **never**
  mapped to KiCad fields: the user does not want distributor/JLCPCB data on parts or BOMs.
  Do not add them to `tools/gen_dbl.py`.
- **MPN_Check / ALT_Check:** `JLC <date>` (in catalog, value matches), `JLC <date> (MPN only)`
  (in catalog, listing has no value), `pattern` (built from the ordering code, not confirmed).
- **Hand-added resistors** (other tolerances or families in these cases, e.g. 0.1% thin film,
  5%, current sense) go in `RES_<case>.extra.csv` with the same Part ID format and columns.
  The Part ID's tolerance and power reflect that part (`RES 10K 0.1% 1/10W 0603`).
  A case with no table (2010, 2512, through-hole) needs a new table: ask first.

## Ceramic capacitors — DRAFT (confirm with the user before treating as final)

- **Tables:** `CAP_0201` ... `CAP_1210`. Generated from the catalog: one row per distinct
  (case, value, voltage, dielectric, tolerance) that **Yageo CC** lists in C0G (NP0 written
  as C0G), X5R or X7R. Alternate: Samsung CL, else Murata GRM, else the most-stocked other
  maker; else a higher-spec drop-in.
- **Part ID:** `CAP <value> <voltage> <dielectric> <tolerance> <case>`, e.g. `CAP 100nF 50V X7R 10% 0603`.
- **Description:** `CAP CER <VALUE> <voltage> <dielectric> <tolerance> <case>`, e.g. `CAP CER 100NF 50V X7R 10% 0603`.
- **Value notation:** pF below 1nF, nF below 1uF, then uF: `4.7pF`, `100pF`, `10nF`, `100nF`, `1uF`, `22uF`. Voltages above 999V as `1kV`.
- **Columns:** as resistors, with Dielectric instead of Power. Symbol `Device:C`,
  footprint `Capacitor_SMD:C_<case>_<metric>Metric`.
- **Shown on the schematic:** Value, Voltage, Dielectric, Case. LCSC, MPN_Check and ALT_Check
  are library records only, as for resistors.

## Rules

- KiCad library files (`.kicad_sym`, `.kicad_mod`, `sym-lib-table`, `fp-lib-table`) change only
  through Konnect's tools (see the `konnect` skill). The CSVs, scripts and docs in this repo are
  plain files and are edited normally.
- Specs come from the catalog or a datasheet, never from memory. Say where each came from.
- Never commit `lexa-parts.sqlite` (it is in `.gitignore`).
- Placed parts do not update when a row changes: tell the user to run
  Tools > Update Symbols from Library in the schematic editor.
