"""Turn a KiCad symbol into a Konnect create_symbol payload, and compare two symbols.

Lexa symbols are written only through Konnect's create_symbol / delete_symbol.
This script never writes a KiCad file: it resolves a source symbol (following
`extends`), and prints the create_symbol arguments that redraw it in
symbols/Lexa_Symbols.kicad_sym under a new name.

  python tools/sym_payload.py payload <Lib:Name> <NewName> <out.json>
  python tools/sym_payload.py compare <Lib:Name> <Lib:Name>    exit 1 on a difference

Konnect cannot hide a pin. A hidden pin that sits exactly on a visible pin with
the same name is folded into it as a KiCad 10 stacked number ("[A1,A12]"); any
other hidden pin becomes visible. Pin-name offsets, descriptions and keywords
are not carried (the CSV rows supply descriptions). Text and bezier items are
reported as unsupported.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_parts import symbol_lib  # noqa: E402

LEXA_SYM = str(Path(__file__).resolve().parent.parent / "symbols" / "Lexa_Symbols.kicad_sym").replace("\\", "/")
FILL = {"none": "none", "outline": "outline", "background": "background", "color": "background"}


def kids(n, k):
    return [c for c in n if isinstance(c, list) and c and c[0] == k]


def kid(n, k):
    x = kids(n, k)
    return x[0] if x else None


def f(v):
    return round(float(v), 4)


def resolve(ref):
    lib, _, name = ref.partition(":")
    syms = symbol_lib(lib)
    node = syms.get(name)
    if node is None:
        sys.exit(f"symbol not found: {ref}")
    top = node
    while True:
        parent = kid(node, "extends")
        if parent is None:
            return top, node
        node = syms[parent[1]]


def hidden(n):
    return "hide" in n or any(isinstance(c, list) and c[0] == "hide" and c[1:2] == ["yes"] for c in n)


def stroke(n):
    s = kid(n, "stroke")
    return f(kid(s, "width")[1]) if s is not None and kid(s, "width") is not None else 0.0


def fill(n):
    x = kid(n, "fill")
    return FILL.get(kid(x, "type")[1], "none") if x is not None and kid(x, "type") is not None else "none"


def xy(n):
    return {"x": f(n[1]), "y": f(n[2])}


def graphic(n, unsupported):
    k = n[0]
    if k == "rectangle":
        return [{"type": "rect", "start": xy(kid(n, "start")), "end": xy(kid(n, "end")),
                 "stroke_width_mm": stroke(n), "fill": fill(n)}]
    if k == "circle":
        return [{"type": "circle", "center": xy(kid(n, "center")), "radius_mm": f(kid(n, "radius")[1]),
                 "stroke_width_mm": stroke(n), "fill": fill(n)}]
    if k == "arc":
        return [{"type": "arc", "start": xy(kid(n, "start")), "mid": xy(kid(n, "mid")), "end": xy(kid(n, "end")),
                 "stroke_width_mm": stroke(n)}]
    if k == "polyline":
        pts = [xy(p) for p in kid(n, "pts") if isinstance(p, list) and p[0] == "xy"]
        if len(pts) == 2:
            return [{"type": "line", "start": pts[0], "end": pts[1], "stroke_width_mm": stroke(n)}]
        return [{"type": "poly", "points": pts, "stroke_width_mm": stroke(n), "fill": fill(n)}]
    unsupported.append(k)
    return []


def collect(node):
    """unit number -> {'pins': [...], 'graphics': [...]} ; unit 0 = shared by all units."""
    units, unsupported = {}, []
    for sub in kids(node, "symbol"):
        m = re.search(r"_(\d+)_(\d+)$", sub[1])
        unit, style = int(m.group(1)), int(m.group(2))
        if style == 2:
            unsupported.append("De Morgan body style")
            continue
        u = units.setdefault(unit, {"pins": [], "graphics": []})
        for c in sub[2:]:
            if not isinstance(c, list):
                continue
            if c[0] == "pin":
                at = kid(c, "at")
                u["pins"].append({"number": kid(c, "number")[1], "name": kid(c, "name")[1], "type": c[1],
                                  "style": c[2], "x": f(at[1]), "y": f(at[2]),
                                  "angle": f(at[3]) if len(at) > 3 else 0.0,
                                  "length": f(kid(c, "length")[1]), "hidden": hidden(c)})
                if kid(c, "alternate") is not None:
                    unsupported.append("alternate pin functions")
            elif c[0] in ("rectangle", "circle", "arc", "polyline", "text", "bezier", "text_box"):
                u["graphics"].extend(graphic(c, unsupported))
    return units, unsupported


def stack(pins):
    """Fold hidden pins lying on a visible pin of the same name into a stacked number."""
    out, folded = [], 0
    visible = [p for p in pins if not p["hidden"]]
    for p in pins:
        if not p["hidden"]:
            out.append(dict(p))
    for p in pins:
        if not p["hidden"]:
            continue
        host = next((o for o in out if (o["x"], o["y"]) == (p["x"], p["y"]) and o["name"] == p["name"]), None)
        if host is not None and p in pins and any(v is not p for v in visible):
            nums = host["number"][1:-1].split(",") if host["number"].startswith("[") else [host["number"]]
            host["number"] = "[" + ",".join(nums + [p["number"]]) + "]"
            folded += 1
        else:
            out.append(dict(p))
    for p in out:
        p.pop("hidden")
        if p["style"] == "line":
            p.pop("style")
    return out, folded


def flags(top, base):
    pin_names, pin_numbers = kid(base, "pin_names"), kid(base, "pin_numbers")
    show_names = not (pin_names is not None and hidden(pin_names))
    show_numbers = not (pin_numbers is not None and hidden(pin_numbers))
    ref = next((c[2] for c in kids(top, "property") if c[1] == "Reference"), "U")
    return show_names, show_numbers, ref


def payload(ref, new_name):
    top, base = resolve(ref)
    units, unsupported = collect(base)
    show_names, show_numbers, prefix = flags(top, base)
    prefix = prefix.rstrip("0123456789?") or prefix  # a Reference value like "U2" or "R?" means prefix "U"/"R"
    shared = units.pop(0, {"pins": [], "graphics": []})
    args = {"library_path": LEXA_SYM, "name": new_name, "reference_prefix": prefix, "value": new_name,
            "show_pin_names": show_names, "show_pin_numbers": show_numbers}
    ds = next((c[2] for c in kids(top, "property") if c[1] == "Datasheet"), "")
    if ds and ds != "~":
        args["datasheet"] = ds
    folded = 0
    if len(units) <= 1:
        u = units.get(1, {"pins": [], "graphics": []})
        pins, folded = stack(shared["pins"] + u["pins"])
        args["pins"] = pins
        args["graphics"] = shared["graphics"] + u["graphics"]
    else:
        args["units"] = []
        for n in sorted(units):
            pins, k = stack(shared["pins"] + units[n]["pins"])
            folded += k
            g = shared["graphics"] + units[n]["graphics"]
            entry = {"pins": pins}
            if g:
                entry["graphics"] = g
            args["units"].append(entry)
    return {"source": ref, "name": new_name, "folded_hidden_pins": folded,
            "unsupported": sorted(set(unsupported)), "args": args}


def summary(ref):
    """Pins (number set per position, name, type, style, length) and graphics, per unit."""
    top, base = resolve(ref)
    units, _ = collect(base)
    shared = units.pop(0, {"pins": [], "graphics": []})
    out = {}
    for n in sorted(units) or [1]:
        u = units.get(n, {"pins": [], "graphics": []})
        pins = {}
        for p in shared["pins"] + u["pins"]:
            nums = p["number"][1:-1].split(",") if p["number"].startswith("[") else [p["number"]]
            for num in nums:
                pins[num] = (p["name"], p["type"], p["x"], p["y"], p["angle"], p["length"], p["style"])
        g = sorted(json.dumps(x, sort_keys=True) for x in shared["graphics"] + u["graphics"])
        out[n] = {"pins": pins, "graphics": g}
    return out


def compare(a, b):
    sa, sb = summary(a), summary(b)
    bad = []
    if set(sa) != set(sb):
        return [f"units {sorted(sa)} vs {sorted(sb)}"]
    for n in sa:
        pa, pb = sa[n]["pins"], sb[n]["pins"]
        if set(pa) != set(pb):
            bad.append(f"unit {n} pin numbers differ: {sorted(set(pa) ^ set(pb))[:8]}")
        for num in set(pa) & set(pb):
            if pa[num] != pb[num]:
                bad.append(f"unit {n} pin {num}: {pa[num]} vs {pb[num]}")
        if sa[n]["graphics"] != sb[n]["graphics"]:
            bad.append(f"unit {n} graphics ({len(sa[n]['graphics'])} vs {len(sb[n]['graphics'])})")
    return bad


def pin_types(ref):
    """number -> electrical type, for checking that a copy keeps every pin's type."""
    top, base = resolve(ref)
    units, _ = collect(base)
    out = {}
    for u in units.values():
        for p in u["pins"]:
            nums = p["number"][1:-1].split(",") if p["number"].startswith("[") else [p["number"]]
            for num in nums:
                out[num] = p["type"]
    return out


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "payload":
        res = payload(sys.argv[2], sys.argv[3])
        Path(sys.argv[4]).write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(res["name"], "folded:", res["folded_hidden_pins"], "unsupported:", res["unsupported"])
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        bad = compare(sys.argv[2], sys.argv[3])
        print("same" if not bad else "DIFFERENT:\n  " + "\n  ".join(bad[:20]))
        sys.exit(1 if bad else 0)
    else:
        sys.exit(__doc__)
