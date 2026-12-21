"""Generate the ceramic capacitor (MLCC) tables from a JLCPCB catalog snapshot.

Writes database/CAP_<case>.csv for 0201, 0402, 0603, 0805, 1206, 1210.

Unlike resistors, MLCC availability (value x voltage x dielectric x case) is too
irregular to build from part-number patterns, so every row comes from a real
catalog part:
  - Primary: Yageo CC series. One row per distinct
    (case, capacitance, voltage, dielectric, tolerance) the catalog lists.
    When several Yageo parts share that combination, the most-stocked one is used.
  - Alternate: the most-stocked Samsung CL part with the same combination,
    else the most-stocked Murata GRM part, else the most-stocked part from any
    other maker. With no exact match, the alternate is a drop-in with an
    equal-or-better spec (same value and case, voltage >=, tolerance <=, same
    dielectric or X7R for X5R), marked "(higher spec)" in ALT_Check.
    Rows with neither keep ALT empty.
  - Listings that omit the tolerance get it from the Yageo/Samsung/Murata
    ordering code (J = 5%, K = 10%, C = 0.25pF, ...).
Dielectrics: C0G (NP0 is written as C0G), X5R, X7R. Others are skipped.

Usage: python tools/gen_capacitors.py <path-to-jlcpcb.db>
"""
import csv
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "database"
CASES = {"0201": "0603", "0402": "1005", "0603": "1608", "0805": "2012",
         "1206": "3216", "1210": "3225"}
PRIMARY = ("Yageo", "YAGEO", "CC%")
ALTERNATES = [("Samsung", "Samsung Electro-Mechanics", "CL%"),
              ("Murata", "Murata Electronics", "GRM%")]
DIELECTRICS = {"C0G": "C0G", "NP0": "C0G", "NPO": "C0G", "X5R": "X5R", "X7R": "X7R"}

# Same columns as the hand-curated CAP_SMD / CAP_THT tables (electrolytic, supercap, ...):
# every capacitor type shares one CAP column set, with Type/ESR/Lifetime for non-ceramics.
COLUMNS = ["Part ID", "Description", "Value", "Voltage", "Dielectric", "Tolerance",
           "Case", "Type", "ESR", "Lifetime", "MFG", "MPN", "LCSC", "MPN_Check", "ALT_MFG_1",
           "ALT_MPN_1", "ALT_Check", "Symbol", "Footprint", "Datasheet", "Keywords"]

CAP_RE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(pF|nF|uF|µF|μF)\b")
VOLT_RE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(k?)V\b")
# Yageo CC voltage code (12th character, after the dielectric). Learned from the catalog:
# each code maps to exactly one voltage across every Yageo CC listing that states one.
YAGEO_VOLTS = {"4": 4, "5": 6.3, "6": 10, "7": 16, "8": 25, "G": 35, "9": 50, "0": 100,
               "A": 200, "Y": 250, "B": 500, "Z": 630, "C": 1000, "D": 2000, "S": 2500, "E": 3000}
DIEL_RE = re.compile(r"\b(C0G|NP0|NPO|X5R|X7R)\b")
TOL_RE = re.compile(r"±\s*(\d+(?:\.\d+)?)\s*(%|pF)")


TOL_CODES = {"A": "0.05pF", "B": "0.1pF", "C": "0.25pF", "D": "0.5pF", "F": "1%",
             "G": "2%", "J": "5%", "K": "10%", "M": "20%"}


YAGEO = "YAGEO"
SAMSUNG = "Samsung Electro-Mechanics"
MURATA = "Murata Electronics"


def code_value_mpf(code):
    """3-character EIA capacitance code in pF -> milli-pF: '104' = 100nF, '4R7' = 4.7pF."""
    if len(code) != 3:
        return None
    if "R" in code:
        try:
            return round(float(code.replace("R", ".")) * 1000)
        except ValueError:
            return None
    if not code.isdigit():
        return None
    return int(code[:2]) * 10 ** int(code[2]) * 1000


def decode_mpn(mpn, mfr):
    """Fields readable from the ordering code, only for makers whose scheme is known.
    Yageo CC (e.g. CC0603JRNPO9BN100): [6] tolerance, [8:11] dielectric, [11] voltage,
    last 3 characters value. Samsung CL [8] and Murata GRM [13]: tolerance only.
    Other makers return nothing, even if their part numbers look similar (TORCH uses CC too)."""
    out = {}
    if mfr == YAGEO and mpn.startswith("CC") and len(mpn) >= 15:
        out["tol"] = TOL_CODES.get(mpn[6])
        out["diel"] = DIELECTRICS.get(mpn[8:11])
        v = YAGEO_VOLTS.get(mpn[11])
        out["volts"] = v
        out["mpf"] = code_value_mpf(mpn[-3:])
    elif mfr == SAMSUNG and mpn.startswith("CL") and len(mpn) > 8:
        out["tol"] = TOL_CODES.get(mpn[8])
    elif mfr == MURATA and mpn.startswith("GRM") and len(mpn) > 13:
        out["tol"] = TOL_CODES.get(mpn[13])
    elif mfr == "TORCH" and mpn.startswith("CC") and mpn.endswith("N") and len(mpn) > 2:
        out["tol"] = TOL_CODES.get(mpn[-2])  # CC0603CG50V0R8BN: B = 0.1pF
    return {k: v for k, v in out.items() if v is not None}


def parse(desc, mpn="", mfr=""):
    """(capacitance in milli-pF, volts text, dielectric, tolerance text) or None.
    The listing's description is used first; a field it omits comes from the ordering code
    where that maker's scheme is known (see decode_mpn)."""
    c, v, d, t = CAP_RE.search(desc), VOLT_RE.search(desc), DIEL_RE.search(desc), TOL_RE.search(desc)
    code = decode_mpn(mpn, mfr)
    if c:
        mult = {"pF": 1, "nF": 1e3, "uF": 1e6, "µF": 1e6, "μF": 1e6}[c.group(2)]
        mpf = round(float(c.group(1)) * mult * 1000)  # milli-pF, so 0.5pF stays an integer
    else:
        mpf = code.get("mpf")
    volts = float(v.group(1)) * (1000 if v.group(2) else 1) if v else code.get("volts")
    diel = DIELECTRICS[d.group(1)] if d else code.get("diel")
    tol = fmt(float(t.group(1))) + t.group(2) if t else code.get("tol")
    if mpf is None or volts is None or diel is None or tol is None:
        return None
    vtext = fmt(volts / 1000) + "kV" if volts >= 1000 else fmt(volts) + "V"
    return mpf, vtext, diel, tol


def fmt(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def value_text(mpf):
    pf = mpf / 1000
    if pf < 1000:
        return fmt(pf) + "pF"
    if pf < 1e6:
        return fmt(pf / 1e3) + "nF"
    return fmt(pf / 1e6) + "uF"


def load(db, mfr_name, pattern, case):
    """{key: (mpn, lcsc, datasheet, manufacturer)} with the most-stocked part per key.
    mfr_name None means any manufacturer except Yageo."""
    best = {}
    if mfr_name is None:
        where, params = "Manufacturer not in ('YAGEO', '--', '')", ()
    else:
        where, params = "Manufacturer = ? and MFR_Part like ?", (mfr_name, pattern)
    rows = db.execute(
        "select MFR_Part, LCSC, Datasheet, Description, Stock, Manufacturer from components "
        f"where {where} and Package = ? "
        "and Category like '%Multilayer Ceramic%' order by Stock desc",
        params + (case,))
    for mpn, lcsc, ds, desc, stock, mfr in rows:
        p = parse(desc, mpn, mfr)
        if p and p not in best:
            best[p] = (mpn, lcsc, ds, mfr)
    return best


DIEL_OK = {"C0G": ("C0G",), "X7R": ("X7R",), "X5R": ("X5R", "X7R")}


def num(t):
    """'50V' -> 50, '1kV' -> 1000, '10%' -> 10, '0.25pF' -> 0.25"""
    for suffix, mult in (("kV", 1000), ("V", 1), ("%", 1), ("pF", 1)):
        if t.endswith(suffix):
            return float(t[: -len(suffix)]) * mult
    raise ValueError(t)


def upgrade(key, tables):
    """Best drop-in substitute with an equal-or-better spec: same capacitance,
    voltage >= and tolerance <= (same unit), same or better dielectric.
    Prefers the lowest voltage, then the listed maker order, then stock order."""
    mpf, volts, diel, tol = key
    best = None
    for rank, (label, table) in enumerate(tables):
        for (m, v, d, t), part in table.items():
            if m != mpf or d not in DIEL_OK[diel]:
                continue
            if num(v) < num(volts) or t[-1] != tol[-1] or num(t) > num(tol):
                continue
            score = (num(v), rank)
            if best is None or score < best[0]:
                best = (score, label or short_mfr(part[3]), part[0])
    return best and best[1:]


DISTRIBUTOR_HOSTS = ("lcsc.com", "jlcpcb.com")


def clean_datasheet(url):
    """Keep only manufacturer datasheet links: distributor-hosted (LCSC/JLCPCB) URLs are dropped."""
    host = re.sub(r"^https?://([^/]+).*", r"\1", url or "").lower()
    return "" if any(host == h or host.endswith("." + h) for h in DISTRIBUTOR_HOSTS) else (url or "")


def short_mfr(name):
    """'FH (Guangdong Fenghua Advanced Tech)' -> 'FH'; 'Samsung Electro-Mechanics' -> 'Samsung'."""
    known = {"Samsung Electro-Mechanics": "Samsung", "Murata Electronics": "Murata"}
    return known.get(name, name.split(" (")[0])


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    snap = db.execute("select value from meta where key = 'feed_last_modified'").fetchone()
    stamp = "JLC " + (snap[0][:10] if snap else "snapshot")
    OUT_DIR.mkdir(exist_ok=True)

    for case, metric in CASES.items():
        prim = load(db, PRIMARY[1], PRIMARY[2], case)
        alts = [(label, load(db, name, pat, case)) for label, name, pat in ALTERNATES]
        alts.append((None, load(db, None, None, case)))  # any other maker, most stocked
        rows, alt_used = [], Counter()
        def volts_num(t):
            return float(t[:-2]) * 1000 if t.endswith("kV") else float(t[:-1])

        for key in sorted(prim, key=lambda k: (k[2], k[0], volts_num(k[1]), k[3])):
            mpf, volts, diel, tol = key
            mpn, lcsc, ds, _ = prim[key]
            alt_mfg = alt_mpn = alt_check = ""
            for label, table in alts:
                if key in table:
                    alt_mfg = label or short_mfr(table[key][3])
                    alt_mpn = table[key][0]
                    alt_check = stamp
                    break
            if not alt_mpn:
                up = upgrade(key, alts)
                if up:
                    alt_mfg, alt_mpn = up
                    alt_check = stamp + " (higher spec)"
            alt_used["exact" if alt_check == stamp else "higher spec" if alt_mpn else "none"] += 1
            val = value_text(mpf)
            rows.append({
                "Part ID": f"CAP {val} {volts} {diel} {tol} {case}",
                "Description": f"CAP CER {val.upper()} {volts} {diel} {tol} {case}",
                "Value": val,
                "Voltage": volts,
                "Dielectric": diel,
                "Tolerance": tol,
                "Case": case,
                "Type": "Ceramic",
                "ESR": "",
                "Lifetime": "",
                "MFG": "Yageo",
                "MPN": mpn,
                "LCSC": lcsc,
                "MPN_Check": stamp,
                "ALT_MFG_1": alt_mfg,
                "ALT_MPN_1": alt_mpn,
                "ALT_Check": alt_check,
                "Symbol": "Lexa_Symbols:C",
                "Footprint": f"Lexa_Footprints:C_{case}_{metric}Metric",
                "Datasheet": clean_datasheet(ds),
                "Keywords": f"C cap capacitor ceramic MLCC {diel} {case} {val}",
            })
        with (OUT_DIR / f"CAP_{case}.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)
        diel_counts = Counter(r["Dielectric"] for r in rows)
        print(f"{case}: {len(rows)} rows | {dict(diel_counts)} | alternates {dict(alt_used)}")


if __name__ == "__main__":
    main()
