"""Check every part in database/*.csv against the KiCad libraries.

For each distinct Symbol/Footprint pair:
  - the symbol exists (KiCad standard library or symbols/Lexa_Symbols.kicad_sym)
  - the footprint exists (KiCad standard library or footprints/Lexa_Footprints.pretty)
  - every symbol pin number has a pad, and every numbered pad has a pin
Also: no distributor (LCSC/JLCPCB) datasheet links, Exclude_* is 0/1/empty.

Usage:  python tools/check_parts.py            (all tables)
        python tools/check_parts.py IC CONN    (only these tables)
Set KICAD_SYMBOL_DIR / KICAD_FOOTPRINT_DIR if KiCad is not in the default place.
Exit code 1 if anything fails.
"""
import csv
import os
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "database"
KICAD = Path(os.environ.get("KICAD_SHARE", "C:/Program Files/KiCad/10.0/share/kicad"))
SYM_DIR = Path(os.environ.get("KICAD_SYMBOL_DIR", KICAD / "symbols"))
FP_DIR = Path(os.environ.get("KICAD_FOOTPRINT_DIR", KICAD / "footprints"))
LOCAL_SYM = {"Lexa_Symbols": ROOT / "symbols" / "Lexa_Symbols.kicad_sym"}
LOCAL_FP = {"Lexa_Footprints": ROOT / "footprints" / "Lexa_Footprints.pretty"}


def parse(text):
    """Minimal s-expression parser: lists of strings."""
    stack, cur, i, n = [], [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "(":
            stack.append(cur)
            cur = []
            i += 1
        elif ch == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
            i += 1
        elif ch == '"':
            j, buf = i + 1, []
            while text[j] != '"':
                if text[j] == "\\":
                    j += 1
                buf.append(text[j])
                j += 1
            cur.append("".join(buf))
            i = j + 1
        elif ch.isspace():
            i += 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '()"':
                j += 1
            cur.append(text[i:j])
            i = j
    return cur[0]


@lru_cache(maxsize=None)
def user_sym_libs():
    """Nickname -> path for .kicad_sym entries in KiCad's global sym-lib-table (read-only)."""
    table = Path(os.environ.get("APPDATA", "")) / "kicad" / "10.0" / "sym-lib-table"
    out = {}
    if table.exists():
        for lib in parse(table.read_text(encoding="utf-8"))[1:]:
            if isinstance(lib, list) and lib[:1] == ["lib"]:
                d = {c[0]: c[1] for c in lib[1:] if isinstance(c, list) and len(c) > 1}
                uri = d.get("uri", "").replace("${KICAD10_SYMBOL_DIR}", str(SYM_DIR))
                if d.get("type") == "KiCad" and uri.endswith(".kicad_sym") and "${" not in uri:
                    out[d["name"]] = Path(uri)
    return out


@lru_cache(maxsize=None)
def symbol_lib(lib):
    """name -> symbol node for one library (single file or KiCad 10 .kicad_symdir)."""
    if lib in LOCAL_SYM:
        files = [LOCAL_SYM[lib]]
    elif lib in user_sym_libs():
        files = [user_sym_libs()[lib]]
    elif (SYM_DIR / f"{lib}.kicad_symdir").is_dir():
        files = sorted((SYM_DIR / f"{lib}.kicad_symdir").glob("*.kicad_sym"))
    else:
        files = [SYM_DIR / f"{lib}.kicad_sym"]
    syms = {}
    for f in files:
        if f.exists():
            for node in parse(f.read_text(encoding="utf-8")):
                if isinstance(node, list) and node[:1] == ["symbol"]:
                    syms[node[1]] = node
    return syms


def symbol_pins(ref):
    lib, _, name = ref.partition(":")
    syms = symbol_lib(lib)
    node = syms.get(name)
    if node is None:
        return None
    seen = set()
    while True:  # derived symbol (possibly several levels): pins come from the root parent
        parent = next((c[1] for c in node if isinstance(c, list) and c[:1] == ["extends"]), None)
        if parent is None:
            break
        if parent in seen or parent not in syms:
            return None
        seen.add(parent)
        node = syms[parent]
    pins = []

    def walk(n):
        for ch in n:
            if isinstance(ch, list):
                if ch[:1] == ["pin"]:
                    num = next((x[1] for x in ch if isinstance(x, list) and x[:1] == ["number"]), None)
                    if num and num.startswith("[") and num.endswith("]"):
                        pins.extend(x.strip() for x in num[1:-1].split(","))  # stacked pins
                    elif num:
                        pins.append(num)
                else:
                    walk(ch)
    walk(node)
    return pins


def footprint_path(ref):
    lib, _, name = ref.partition(":")
    return LOCAL_FP.get(lib, FP_DIR / f"{lib}.pretty") / f"{name}.kicad_mod"


@lru_cache(maxsize=None)
def footprint_pads(ref):
    path = footprint_path(ref)
    if not path.exists():
        return None
    root = parse(path.read_text(encoding="utf-8"))
    return [c[1] for c in root if isinstance(c, list) and c[:1] == ["pad"]]


# Every part uses Lexa_Symbols / Lexa_Footprints. These stock footprints have features
# Konnect cannot write (slot drills, per-pad mask margins, keep-out zones), so they stay
# KiCad references until they can be re-created.
STOCK_FP_ALLOWED = {
    "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
    "Package_LGA:Nordic_nRF9151-LAxx_LGA-80-33EP_12.1x11.1mm_P0.5mm",
    "Button_Switch_SMD:SW_SPST_SKQG_WithoutStem",
}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    only = set(sys.argv[1:])
    if not SYM_DIR.is_dir() or not FP_DIR.is_dir():
        sys.exit(f"KiCad libraries not found under {KICAD}; set KICAD_SHARE")
    pairs, errors, ids = {}, [], set()
    for p in sorted(DB.glob("*.csv")):
        table = p.name.split(".")[0]
        if only and table not in only:
            continue
        with p.open(newline="", encoding="utf-8-sig") as f:
            raw = [x for x in csv.reader(f) if x]
        for n, x in enumerate(raw[1:], start=2):
            if len(x) != len(raw[0]):
                errors.append(f"{p.name} line {n}: {len(x)} columns, expected {len(raw[0])} (unquoted comma?)")
        with p.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                where = f"{p.name}: {r['Part ID']}"
                if not r["Symbol"]:
                    errors.append(f"{where}: no Symbol")
                    continue
                if not r["Footprint"] and r.get("Exclude_Board") != "1":
                    errors.append(f"{where}: no Footprint (allowed only with Exclude_Board=1)")
                pairs.setdefault((r["Symbol"], r["Footprint"]), []).append(where)
                ids.add(r["Part ID"])
                if not r["Symbol"].startswith("Lexa_Symbols:"):
                    errors.append(f"{where}: symbol {r['Symbol']!r} is not in Lexa_Symbols")
                fp = r["Footprint"]
                if fp and not fp.startswith("Lexa_Footprints:") and fp not in STOCK_FP_ALLOWED:
                    errors.append(f"{where}: footprint {fp!r} is not in Lexa_Footprints")
                ds = r.get("Datasheet", "").lower()
                if "lcsc" in ds or "jlcpcb" in ds:
                    errors.append(f"{where}: distributor datasheet link {r['Datasheet']}")
                for col in ("Exclude_BOM", "Exclude_Board"):
                    if r.get(col, "") not in ("", "0", "1"):
                        errors.append(f"{where}: {col} must be 0/1, got {r[col]!r}")
    alt_file = DB / "overlays" / "alternates.csv"
    if alt_file.exists() and not only:
        with alt_file.open(newline="", encoding="utf-8-sig") as f:
            for n, r in enumerate(csv.DictReader(f), start=2):
                if r["Part ID"] not in ids:
                    errors.append(f"overlays/alternates.csv line {n}: unknown Part ID {r['Part ID']!r}")
                if not r["MFG"] or not r["MPN"]:
                    errors.append(f"overlays/alternates.csv line {n}: MFG and MPN required")
    for (sym, fp), used in sorted(pairs.items()):
        first = f"{used[0]}" + (f" (+{len(used) - 1} more)" if len(used) > 1 else "")
        pins = symbol_pins(sym)
        if not fp:  # board-excluded part with no footprint: only the symbol must exist
            if pins is None:
                errors.append(f"{first}: symbol {sym!r} not found")
            continue
        pads = footprint_pads(fp)
        if pins is None:
            errors.append(f"{first}: symbol {sym!r} not found")
        if pads is None:
            errors.append(f"{first}: footprint {fp!r} not found")
        if pins is None or pads is None:
            continue
        ps, pd = set(pins), {x for x in pads if x}
        if ps - pd:
            errors.append(f"{first}: {sym} pins with no pad on {fp}: {sorted(ps - pd)[:10]}")
        if pd - ps:
            errors.append(f"{first}: {fp} pads with no pin in {sym}: {sorted(pd - ps)[:10]}")
    for e in errors:
        print("FAIL", e)
    print(f"checked {sum(len(u) for u in pairs.values())} parts, {len(pairs)} symbol/footprint "
          f"pairs: {len(errors)} problem(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
