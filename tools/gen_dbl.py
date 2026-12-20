"""Write Lexa_Parts.kicad_dbl: one KiCad library per database table.

Each table family (RES_, CAP_, ...) has its own field list, stating which fields are
shown when a part is placed and which appear as chooser columns. Run after adding a
table. Usage: python tools/gen_dbl.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "database"


def field(col, on_add=False, chooser=True):
    f = {"column": col, "name": col, "visible_on_add": on_add,
         "visible_in_chooser": chooser, "show_name": False}
    if col == "Value":
        f["inherit_properties"] = True
    return f


# Only these columns become fields on a placed part (and so in the BOM). LCSC, MPN_Check and
# ALT_Check stay in the CSVs as library records but are deliberately not mapped.
TRAILER = [field("MFG"), field("MPN"),
           field("ALT_MFG_1", chooser=False), field("ALT_MPN_1", chooser=False),
           field("Datasheet", chooser=False)]

FAMILIES = {
    # prefix: (library name prefix, fields)
    "RES_": ("RES", [field("Value", True), field("Tolerance", True), field("Case", True),
                     field("Power"), field("Voltage")] + TRAILER),
    "CAP_": ("CAP", [field("Value", True), field("Voltage", True), field("Dielectric", True),
                     field("Case", True), field("Tolerance")] + TRAILER),
}


def main():
    libs = []
    for p in sorted(DB.glob("*.csv")):
        if p.name.count(".") != 1:
            continue  # .extra.csv files join their table
        table = p.stem
        fam = next((k for k in FAMILIES if table.startswith(k)), None)
        if fam is None:
            raise SystemExit(f"{p.name}: no field list for this table family in gen_dbl.py")
        name_prefix, fields = FAMILIES[fam]
        libs.append({
            "name": f"{name_prefix} {table[len(fam):]}",
            "table": table,
            "key": "Part ID",
            "symbols": "Symbol",
            "footprints": "Footprint",
            "fields": fields,
            "properties": {"description": "Description", "keywords": "Keywords"},
        })
    cfg = {
        "meta": {"version": 0},
        "name": "Lexa Parts",
        "description": "Lexa component database (BOM-ready parts)",
        "source": {
            "type": "odbc", "dsn": "", "username": "", "password": "", "timeout_seconds": 2,
            "connection_string": "Driver={SQLite3 ODBC Driver};Database=${CWD}/lexa-parts.sqlite",
        },
        "libraries": libs,
    }
    out = ROOT / "Lexa_Parts.kicad_dbl"
    out.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out.name}: " + ", ".join(l["name"] for l in libs))


if __name__ == "__main__":
    main()
