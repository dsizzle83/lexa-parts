# Part conventions (draft - edit to taste)

## Required symbol fields
| Field | Notes |
|---|---|
| Value | Human-readable value, e.g. `10k`, `100nF` |
| Footprint | `Lib:Name` using the LEXA_PARTS libraries |
| Datasheet | URL or path |
| Manufacturer | Exact manufacturer name |
| MPN | Manufacturer part number |
| Supplier | e.g. JLCPCB / LCSC / Digi-Key |
| SPN | Supplier part number (e.g. LCSC `C12345`) |
| Description | One line |

## Naming
- Symbol libraries: `Lexa_<Category>`
- Footprint libraries: `Lexa_<Category>.pretty`
- Part names: use the MPN where one exists; generic passives as `R_0603_10k`.
