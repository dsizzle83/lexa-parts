"""Turn a KiCad footprint (.kicad_mod) into Konnect tool payloads, and compare two footprints.

Lexa footprints are written only through Konnect's MCP tools. This script never
writes a KiCad file: it reads a source footprint and prints the arguments for
create_footprint, set_footprint_graphics (one call per layer),
set_footprint_models, set_footprint_metadata and edit_footprint_pad, in the
order they must be applied.

  python tools/fp_payload.py payload <Lib:Name | path.kicad_mod> <out.json>
  python tools/fp_payload.py compare <source> <copy>     exit 1 on a difference

Features Konnect cannot write (oval drills, chamfered or custom pads, per-pad
mask/paste margins, zones, text items) are listed under "unsupported"; a
footprint that needs them is not copied.
"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_parts import footprint_path, parse  # noqa: E402

LEXA_PRETTY = Path(__file__).resolve().parent.parent / "footprints" / "Lexa_Footprints.pretty"
DEFAULT_LAYERS = ("F.SilkS", "F.Fab", "F.CrtYd")  # layers create_footprint draws on
PAD_PROPS = {"pad_prop_bga": "bga", "pad_prop_fiducial_glob": "fiducial_glob",
             "pad_prop_fiducial_loc": "fiducial_loc", "pad_prop_testpoint": "testpoint",
             "pad_prop_heatsink": "heatsink", "pad_prop_castellated": "castellated",
             "pad_prop_mechanical": "mechanical", "pad_prop_pressfit": "pressfit"}
ZONE = {"0": "none", "1": "thermal", "2": "solid"}
# pad sub-items that carry no geometry we need to reproduce
PAD_IGNORE = {"at", "size", "drill", "layers", "roundrect_rratio", "property", "zone_connect",
              "uuid", "remove_unused_layers", "keep_end_layers", "net", "pinfunction",
              "pintype", "thermal_bridge_angle", "tenting", "teardrops"}


def kids(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def kid(node, key):
    k = kids(node, key)
    return k[0] if k else None


def num(v):
    return float(v)


def pt(node):
    return {"x": num(node[1]), "y": num(node[2])}


def load(ref):
    p = Path(ref) if ref.endswith(".kicad_mod") else footprint_path(ref)
    if p is None or not p.exists():
        sys.exit(f"footprint not found: {ref}")
    return p, parse(p.read_text(encoding="utf-8"))


def stroke_w(node):
    s = kid(node, "stroke")
    if s is not None and kid(s, "width") is not None:
        return num(kid(s, "width")[1])
    w = kid(node, "width")
    return num(w[1]) if w is not None else 0.0


def filled(node):
    f = kid(node, "fill")
    return "solid" if f is not None and f[1] in ("yes", "solid") else "none"


def graphic(node):
    k = node[0]
    w = stroke_w(node)
    if k == "fp_line":
        return {"type": "line", "start": pt(kid(node, "start")), "end": pt(kid(node, "end")), "stroke_width_mm": w}
    if k == "fp_arc":
        return {"type": "arc", "start": pt(kid(node, "start")), "mid": pt(kid(node, "mid")),
                "end": pt(kid(node, "end")), "stroke_width_mm": w}
    if k == "fp_circle":
        c, e = pt(kid(node, "center")), pt(kid(node, "end"))
        return {"type": "circle", "center": c, "radius_mm": round(math.hypot(e["x"] - c["x"], e["y"] - c["y"]), 6),
                "stroke_width_mm": w, "fill": filled(node)}
    if k == "fp_rect":
        return {"type": "rect", "start": pt(kid(node, "start")), "end": pt(kid(node, "end")),
                "stroke_width_mm": w, "fill": filled(node)}
    if k == "fp_poly":
        return {"type": "poly", "points": [pt(x) for x in kid(node, "pts") if isinstance(x, list) and x[0] == "xy"],
                "stroke_width_mm": w, "fill": filled(node)}
    return None


def pad(node, unsupported):
    number, ptype, shape = node[1], node[2], node[3]
    at, size = kid(node, "at"), kid(node, "size")
    p = {"number": number, "type": ptype, "shape": shape, "x": num(at[1]), "y": num(at[2]),
         "width": num(size[1]), "height": num(size[2]),
         "layers": [x for x in kid(node, "layers")[1:]]}
    if len(at) > 3 and num(at[3]):
        p["rotation"] = num(at[3])
    d = kid(node, "drill")
    if d is not None:
        if "oval" in d or any(isinstance(x, list) and x[0] == "offset" for x in d):
            unsupported.append(f"pad {number}: oval or offset drill")
        else:
            p["drill"] = num(d[1])
    if shape == "roundrect":
        p["roundrect_rratio"] = num(kid(node, "roundrect_rratio")[1])
    if shape not in ("rect", "roundrect", "circle", "oval"):
        unsupported.append(f"pad {number}: shape {shape}")
    pr = kid(node, "property")
    if pr is not None and pr[1] in PAD_PROPS:
        p["fabrication_property"] = PAD_PROPS[pr[1]]
    for c in node[4:]:
        if isinstance(c, list) and c[0] not in PAD_IGNORE:
            unsupported.append(f"pad {number}: {c[0]}")
    zc = kid(node, "zone_connect")
    return p, (ZONE[zc[1]] if zc is not None else None)


def payload(ref):
    path, t = load(ref)
    name = path.stem
    out_path = str(LEXA_PRETTY / f"{name}.kicad_mod").replace("\\", "/")
    unsupported, pads, zone_edits, layers, models = [], [], [], {}, []
    attrs, descr, tags = [], "", []
    for c in t[1:]:
        if not isinstance(c, list):
            continue
        k = c[0]
        if k == "pad":
            p, zc = pad(c, unsupported)
            pads.append(p)
            if zc:
                zone_edits.append({"pad_number": p["number"], "zone_connect": zc})
        elif k in ("fp_line", "fp_arc", "fp_circle", "fp_rect", "fp_poly"):
            layers.setdefault(kid(c, "layer")[1], []).append(graphic(c))
        elif k == "model":
            m = {"path": c[1]}
            for key in ("offset", "scale", "rotate"):
                n = kid(c, key)
                if n is not None:
                    xyz = kid(n, "xyz")
                    m[key] = {"x": num(xyz[1]), "y": num(xyz[2]), "z": num(xyz[3])}
            models.append(m)
        elif k == "attr":
            attrs = [a for a in c[1:] if isinstance(a, str)]
        elif k == "descr":
            descr = c[1]
        elif k == "tags":
            seen = []
            for w in c[1].split():
                if w not in seen:
                    seen.append(w)
            tags = seen
        elif k in ("fp_text", "zone", "fp_curve", "solder_mask_margin", "solder_paste_margin",
                   "solder_paste_ratio", "clearance", "zone_connect", "net_tie_pad_groups"):
            if k == "fp_text" and c[1] == "user" and kid(c, "layer")[1] in ("F.Fab", "B.Fab", "Cmts.User", "Dwgs.User"):
                continue  # fab/comment notes; cosmetic, and Konnect cannot write footprint text
            unsupported.append(k)
    calls = [{"tool": "create_footprint", "args": {"output": out_path, "name": name, "description": descr, "pads": pads}}]
    for layer in sorted(set(layers) | set(DEFAULT_LAYERS)):
        g = layers.get(layer)
        args = {"footprint_path": out_path, "selector": {"layer": layer}}
        if g:
            args.update(mode="replace", graphics=g)
        elif layer in DEFAULT_LAYERS:
            args.update(mode="delete")
        calls.append({"tool": "set_footprint_graphics", "args": args})
    if models:
        calls.append({"tool": "set_footprint_models", "args": {"footprint_path": out_path, "mode": "replace", "models": models}})
    calls.append({"tool": "set_footprint_metadata", "args": {"footprint_path": out_path, "description": descr,
                                                              "tags": tags, "attributes": attrs}})
    for z in zone_edits:
        calls.append({"tool": "edit_footprint_pad", "args": {"footprint_path": out_path, "match_all": True, **z}})
    return {"source": str(path), "name": name, "unsupported": sorted(set(unsupported)), "calls": calls}


def summary(ref):
    """Comparable description of a footprint: pads, graphics per layer, models, attributes."""
    path, t = load(ref)
    pads, gfx, models, attrs, descr = [], {}, [], [], ""
    for c in t[1:]:
        if not isinstance(c, list):
            continue
        if c[0] == "pad":
            p, zc = pad(c, [])
            p["zone"] = zc
            pads.append(json.dumps(p, sort_keys=True))
        elif c[0] in ("fp_line", "fp_arc", "fp_circle", "fp_rect", "fp_poly"):
            g = graphic(c)
            if g["type"] == "poly" and len(g["points"]) > 3 and g["points"][0] == g["points"][-1]:
                g["points"] = g["points"][:-1]  # a repeated closing point draws the same polygon
            g = json.loads(json.dumps(g), parse_float=lambda s: round(float(s), 4))
            gfx.setdefault(kid(c, "layer")[1], []).append(json.dumps(g, sort_keys=True))
        elif c[0] == "model":
            models.append(c[1])
        elif c[0] == "attr":
            attrs = sorted(a for a in c[1:] if isinstance(a, str))
        elif c[0] == "descr":
            descr = c[1]
    return {"pads": sorted(pads), "graphics": {k: sorted(v) for k, v in sorted(gfx.items())},
            "models": models, "attrs": attrs, "descr": descr}


def compare(a, b):
    sa, sb = summary(a), summary(b)
    bad = []
    for key in ("pads", "models", "attrs", "descr"):
        if sa[key] != sb[key]:
            bad.append(key)
    for layer in sorted(set(sa["graphics"]) | set(sb["graphics"])):
        if sa["graphics"].get(layer, []) != sb["graphics"].get(layer, []):
            bad.append(f"graphics {layer}")
    return bad


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "payload":
        res = payload(sys.argv[2])
        Path(sys.argv[3]).write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(res["name"], "calls:", len(res["calls"]), "unsupported:", res["unsupported"])
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        bad = compare(sys.argv[2], sys.argv[3])
        print("same" if not bad else "DIFFERENT: " + ", ".join(bad))
        sys.exit(1 if bad else 0)
    else:
        sys.exit(__doc__)
