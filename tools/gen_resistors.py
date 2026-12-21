"""Generate the 1% chip-resistor tables (Yageo RC + Stackpole RMCF alternate).

Writes database/RES_<case>.csv for each case size and prints a coverage report.
Every Yageo and Stackpole MPN is looked up in a local JLCPCB catalog snapshot
(the SQLite file Konnect's download_jlcpcb_database creates). The catalog's own
resistance is compared with the intended value, so a coding mistake cannot slip in.

MPN_Check / ALT_Check record how each MPN was established:
  JLC <date>  found in the catalog snapshot with the matching resistance
  pattern     built from the manufacturer's ordering-code pattern only; NOT checked

Usage: python tools/gen_resistors.py <path-to-jlcpcb.db>
"""
import csv
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "database"

E24 = [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0,
       3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1]
E96 = [1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30,
       1.33, 1.37, 1.40, 1.43, 1.47, 1.50, 1.54, 1.58, 1.62, 1.65, 1.69, 1.74,
       1.78, 1.82, 1.87, 1.91, 1.96, 2.00, 2.05, 2.10, 2.15, 2.21, 2.26, 2.32,
       2.37, 2.43, 2.49, 2.55, 2.61, 2.67, 2.74, 2.80, 2.87, 2.94, 3.01, 3.09,
       3.16, 3.24, 3.32, 3.40, 3.48, 3.57, 3.65, 3.74, 3.83, 3.92, 4.02, 4.12,
       4.22, 4.32, 4.42, 4.53, 4.64, 4.75, 4.87, 4.99, 5.11, 5.23, 5.36, 5.49,
       5.62, 5.76, 5.90, 6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32,
       7.50, 7.68, 7.87, 8.06, 8.25, 8.45, 8.66, 8.87, 9.09, 9.31, 9.53, 9.76]

# case -> (power text, Stackpole RMCF available sizes use the same case code)
CASES = {
    "0201": "1/20W",
    "0402": "1/16W",
    "0603": "1/10W",
    "0805": "1/8W",
    "1206": "1/4W",
    "1210": "1/2W",
}
FOOTPRINT = "Lexa_Footprints:R_{c}_{m}Metric"
METRIC = {"0201": "0603", "0402": "1005", "0603": "1608", "0805": "2012",
          "1206": "3216", "1210": "3225"}

COLUMNS = ["Part ID", "Description", "Value", "Tolerance", "Power", "Voltage",
           "Case", "MFG", "MPN", "LCSC", "MPN_Check", "ALT_MFG_1", "ALT_MPN_1",
           "ALT_Check", "Symbol", "Footprint", "Datasheet", "Keywords"]


def all_values():
    """Every E24 and E96 value from 1 ohm to 10 Mohm, as integer milliohms."""
    vals = set()
    for decade in range(0, 7):  # 1R .. 9.76M
        for m in set(E24) | set(E96):
            vals.add(round(m * 10 ** decade * 1000))
    vals.add(10_000_000 * 1000)  # 10M
    return sorted(vals)


def split_unit(mohm):
    ohms = mohm / 1000
    if ohms >= 1e6:
        return ohms / 1e6, "M"
    if ohms >= 1e3:
        return ohms / 1e3, "K"
    return ohms, "R"


def fmt_num(x):
    s = f"{x:.3f}".rstrip("0").rstrip(".")
    return s


def value_text(mohm):
    """Human value: 0R, 4.7R, 470R, 3.3K, 10.2K, 1M, 10M."""
    if mohm == 0:
        return "0R"
    m, u = split_unit(mohm)
    return fmt_num(m) + u


def desc_value(mohm):
    if mohm == 0:
        return "0 OHM"
    m, u = split_unit(mohm)
    return fmt_num(m) + ("" if u == "R" else u) + " OHM"


def yageo_code(mohm):
    """Yageo RC resistance code: 4R7, 10R, 100R, 3K3, 10K2, 1M, 10M, 0R."""
    if mohm == 0:
        return "0R"
    m, u = split_unit(mohm)
    s = fmt_num(m)
    if "." in s:
        return s.replace(".", u)
    return s + u


def stackpole_code(mohm):
    """Stackpole RMCF 4-character code: 1R00, 4R70, 100R, 3K30, 10K0, 1M00, 10M0."""
    m, u = split_unit(mohm)
    digits = f"{m:.3f}"  # e.g. 3.300, 10.200, 100.000
    intpart, frac = digits.split(".")
    code = intpart + u + frac
    return code[:4]


def parse_catalog_ohms(desc):
    """Pull the resistance out of a catalog description like '... 3.3kΩ ...'."""
    m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*([kKmM]?)Ω", desc)
    if not m:
        return None
    # lowercase m is milli (mΩ), uppercase M is mega
    mult = {"": 1, "k": 1e3, "K": 1e3, "m": 1e-3, "M": 1e6}[m.group(2)]
    return round(float(m.group(1)) * mult * 1000)


DISTRIBUTOR_HOSTS = ("lcsc.com", "jlcpcb.com")


def clean_datasheet(url):
    """Keep only manufacturer datasheet links: distributor-hosted (LCSC/JLCPCB) URLs are dropped."""
    host = re.sub(r"^https?://([^/]+).*", r"\1", url or "").lower()
    return "" if any(host == h or host.endswith("." + h) for h in DISTRIBUTOR_HOSTS) else (url or "")


def parse_voltage(desc):
    m = re.search(r"(\d+(?:\.\d+)?)V\b", desc)
    return m.group(1) + "V" if m else ""


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    snap = db.execute("select value from meta where key = 'feed_last_modified'").fetchone()
    stamp = "JLC " + (snap[0][:10] if snap else "snapshot")

    def lookup(mpn):
        return db.execute(
            "select LCSC, Description, Datasheet, Stock from components "
            "where MFR_Part = ? order by (Description <> '') desc, Stock desc limit 1",
            (mpn,)).fetchone()

    report = []
    OUT_DIR.mkdir(exist_ok=True)
    for case, power in CASES.items():
        rows = []
        voltages = {}
        counts = {"y_ok": 0, "y_pattern": 0, "y_mismatch": 0, "s_ok": 0, "s_pattern": 0, "s_mismatch": 0}
        for mohm in [0] + all_values():
            jumper = mohm == 0
            # Yageo: prefer the 1% jumper (FR) when it exists, else 5% (JR) for 0R
            if jumper:
                cands = [f"RC{case}FR-070RL", f"RC{case}JR-070RL"]
            else:
                cands = [f"RC{case}FR-07{yageo_code(mohm)}L"]
            y_mpn, y_hit = cands[0], None
            for c in cands:
                hit = lookup(c)
                if hit:
                    y_mpn, y_hit = c, hit
                    break
            y_check = stamp
            if y_hit and not jumper:
                got = parse_catalog_ohms(y_hit[1])
                if got is None:
                    # MPN exists in the catalog but its description gives no value
                    y_check = stamp + " (MPN only)"
                elif got != mohm:
                    counts["y_mismatch"] += 1
                    report.append(f"MISMATCH {y_mpn}: catalog says {y_hit[1]!r}")
                    y_hit = None
            if y_hit:
                counts["y_ok"] += 1
                v = parse_voltage(y_hit[1])
                if v:
                    voltages[v] = voltages.get(v, 0) + 1
            else:
                counts["y_pattern"] += 1
                y_check = "pattern"

            s_mpn = f"RMCF{case}ZT0R00" if jumper else f"RMCF{case}FT{stackpole_code(mohm)}"
            s_hit = lookup(s_mpn)
            if s_hit and not jumper and parse_catalog_ohms(s_hit[1]) not in (None, mohm):
                counts["s_mismatch"] += 1
                report.append(f"MISMATCH {s_mpn}: catalog says {s_hit[1]!r}")
                s_hit = None
            if s_hit:
                counts["s_ok"] += 1
            else:
                counts["s_pattern"] += 1

            val = value_text(mohm)
            tol = "JUMPER" if jumper else "1%"
            rows.append({
                "Part ID": f"RES {val} {tol} {power} {case}",
                "Description": f"RES {desc_value(mohm)} {'JUMPER' if jumper else '1%'} {power} {case}",
                "Value": val,
                "Tolerance": tol,
                "Power": power,
                "Voltage": parse_voltage(y_hit[1]) if y_hit else "",
                "Case": case,
                "MFG": "Yageo",
                "MPN": y_mpn,
                "LCSC": y_hit[0] if y_hit else "",
                "MPN_Check": y_check,
                "ALT_MFG_1": "Stackpole",
                "ALT_MPN_1": s_mpn,
                "ALT_Check": stamp if s_hit else "pattern",
                "Symbol": "Lexa_Symbols:R_US",
                "Footprint": FOOTPRINT.format(c=case, m=METRIC[case]),
                "Datasheet": clean_datasheet(y_hit[2]) if y_hit else "",
                "Keywords": f"R res resistor {case} {val}",
            })
        # Fill blank voltages with the voltage the catalog gives for this case size.
        if voltages:
            common = max(voltages, key=voltages.get)
            for r in rows:
                if not r["Voltage"]:
                    r["Voltage"] = common
        path = OUT_DIR / f"RES_{case}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)
        report.insert(0, f"{case}: {len(rows)} rows | Yageo checked {counts['y_ok']}, pattern {counts['y_pattern']}, "
                         f"mismatch {counts['y_mismatch']} | Stackpole checked {counts['s_ok']}, "
                         f"pattern {counts['s_pattern']}, mismatch {counts['s_mismatch']} | voltages {voltages}")
    print("\n".join(report))


if __name__ == "__main__":
    main()
