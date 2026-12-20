# Part conventions

## Resistors (`database/Resistors.csv`)

**Part ID (name):** `RES <value> <tolerance> <power> <case>`, e.g. `RES 3.3K 1% 1/10W 0603`

| Column | Example | Shown on schematic |
|---|---|---|
| Part ID | `RES 3.3K 1% 1/10W 0603` | (library name) |
| Description | `RES 3.3K OHM 1% 1/10W 0603` | no |
| Value | `3.3K` | **yes** |
| Tolerance | `1%` | **yes** |
| Power | `1/10W` | no |
| Voltage | `75V` (max working voltage) | no |
| Case | `0603` | **yes** |
| MFG / MPN | `Yageo` / `RC0603FR-073K3L` | no |
| ALT_MFG_1 / ALT_MPN_1 | at least one alternate for passives | no |
| Symbol | `Device:R_US` | |
| Footprint | `Resistor_SMD:R_0603_1608Metric` | |
| Datasheet | URL | no |
| Keywords | `R res resistor 0603` | |

Value notation: `K`/`M` suffix in capitals (`3.3K`, `10K`, `1M`); `R` for sub-kilohm (`470R`, `4R7`).

To add more alternates, add `ALT_MFG_2`/`ALT_MPN_2` columns to the CSV and matching entries in
`Lexa_Parts.kicad_dbl`.
