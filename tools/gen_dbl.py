"""Write Lexa_Parts.kicad_dbl: one KiCad library per database table.

A table belongs to a class: its name is the class (IC, CONN, ...) or the class plus "_" and a
sub-name (RES_0603, CAP_THT, ...). Each class has its own field list, stating which fields are
shown when a part is placed and which appear as chooser columns. Run after adding a table or
a class. Usage: python tools/gen_dbl.py
"""
import csv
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


# Only these columns become fields on a placed part (and so in the BOM). LCSC, MPN_Check,
# ALT_Check and Notes stay in the CSVs as library records but are deliberately not mapped.
TRAILER = [field("MFG"), field("MPN"),
           field("ALT_MFG_1", chooser=False), field("ALT_MPN_1", chooser=False),
           # filled from database/overlays/alternates.csv by build_db.py (every table has them)
           field("ALT_MFG_2", chooser=False), field("ALT_MPN_2", chooser=False),
           field("ALT_MFG_3", chooser=False), field("ALT_MPN_3", chooser=False),
           field("Datasheet", chooser=False)]


def fields(on_add, chooser, hidden=()):
    """on_add: shown on the schematic when placed (and chooser columns); chooser: chooser
    columns only; hidden: on the part but not in the chooser."""
    return ([field(c, True) for c in on_add] + [field(c) for c in chooser]
            + [field(c, chooser=False) for c in hidden] + TRAILER)


# class: field list. A class is matched by exact table name or "<class>_" prefix.
CLASSES = {
    "RES":   fields(["Value", "Tolerance", "Case"], ["Power", "Voltage"]),
    "CAP":   fields(["Value", "Voltage", "Dielectric", "Case"], ["Tolerance", "Type"],
                    ["ESR", "Lifetime"]),
    "THERM": fields(["Value", "Case"], ["Type", "Beta", "Tolerance", "Power"]),
    "POT":   fields(["Value", "Case"], ["Type", "Tolerance", "Power"]),
    "IND":   fields(["Value", "Case"], ["Tolerance", "Isat", "Irms", "DCR"]),
    "FB":    fields(["Value", "Case"], ["Type", "Current", "DCR"]),
    "XFMR":  fields(["Value"], ["Type", "Ratio", "Isolation", "Case"]),
    "DIODE": fields(["Value"], ["Type", "VR", "IF", "VF", "Case"]),
    "TVS":   fields(["Value"], ["Type", "Channels", "VRWM", "VC", "Power", "Case"]),
    "LED":   fields(["Value"], ["Color", "Wavelength", "VF", "IF", "Case"]),
    "FET":   fields(["Value"], ["Type", "VDS", "ID", "RDS_on", "VGS_th", "Case"]),
    "BJT":   fields(["Value"], ["Type", "VCEO", "IC", "hFE", "Case"]),
    "IC":    fields(["Value"], ["Function", "Supply", "Key_Spec", "Temp", "Case"]),
    "XTAL":  fields(["Value"], ["Type", "Load_Cap", "Tolerance", "Case"]),
    "CONN":  fields(["Value"], ["Type", "Positions", "Pitch", "Mount", "Case"], ["Mating_MPN"]),
    "SW":    fields(["Value"], ["Type", "Rating", "Mount", "Case"]),
    "RLY":   fields(["Value"], ["Type", "Coil", "Contact_Rating", "Case"]),
    "FUSE":  fields(["Value"], ["Type", "Current", "Voltage", "Case"]),
    "MISC":  fields(["Value"], ["Type", "Case"]),
    "MECH":  fields(["Value"], ["Type", "Case"]),
}

# library properties taken from a column when the table has it. KiCad wants the exclude_*
# columns numeric (0/1); build_db.py stores Exclude_* columns as INTEGER.
PROPERTIES = {"description": "Description", "keywords": "Keywords",
              "exclude_from_bom": "Exclude_BOM", "exclude_from_board": "Exclude_Board"}


def class_of(table):
    for cls in CLASSES:
        if table == cls or table.startswith(cls + "_"):
            return cls
    return None


def main():
    libs = []
    for p in sorted(DB.glob("*.csv")):
        if p.name.count(".") != 1:
            continue  # .extra.csv files join their table
        table = p.stem
        cls = class_of(table)
        if cls is None:
            raise SystemExit(f"{p.name}: table is not a known class; add it to CLASSES in gen_dbl.py")
        with p.open(newline="", encoding="utf-8-sig") as f:
            header = next(csv.reader(f))
        flds = CLASSES[cls]
        overlay = {f"ALT_{k}_{n}" for k in ("MFG", "MPN") for n in (2, 3)}
        missing = [f["column"] for f in flds if f["column"] not in header and f["column"] not in overlay]
        if missing:
            raise SystemExit(f"{p.name}: columns {missing} are mapped for class {cls} but missing")
        libs.append({
            "name": table.replace("_", " ", 1),
            "table": table,
            "key": "Part ID",
            "symbols": "Symbol",
            "footprints": "Footprint",
            "fields": flds,
            "properties": {k: v for k, v in PROPERTIES.items() if v in header},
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
