"""Rough STEP reader for lining a vendor 3D model up with a footprint.

    python tools/step_info.py <model.step> [--below AXIS]

Prints the length unit, assembly transforms, every solid's vertex bounding box and the
overall box, and (with --below y or --below z) the x/y/z clusters of vertices that lie
below the board plane on that axis, i.e. the pin tips of a through-hole part.

How to use the numbers (KiCad 10):
- KiCad shows a model as T(offset) . Rz(-rz) . Ry(-ry) . Rx(-rx) . p, in a frame whose Y
  points up the screen (PCB y negated). So the `offset` y stored in the footprint is minus
  the PCB y, and a STEP file with Y up needs `rotate x = -90`.
- Match the model's extents to the footprint's F.Fab outline, its pin tips to the pads and
  its pin-1 mark to pad 1, then check with `kicad-cli pcb render` on a board using it.
- Assembly children are listed with their placement origin; a child's solids are in its own
  frame and must be shifted by that placement (this tool does not apply it).
"""
import collections
import math
import re
import sys


def load(path):
    text = open(path, encoding="latin-1").read()
    text = text[text.index("DATA;") + 5:]
    ents = {}
    for m in re.finditer(r"#(\d+)\s*=\s*(.*?);\s*(?=#\d+\s*=|ENDSEC)", text, re.S):
        ents[int(m.group(1))] = re.sub(r"\s+", " ", m.group(2)).strip()
    return ents


def kind(b):
    return b.split("(", 1)[0].strip()


def refs(b):
    return [int(x) for x in re.findall(r"#(\d+)", b)]


def point(ents, i):
    inner = re.search(r"\(\s*([-+\dEe., ]+)\)\s*\)\s*$", ents[i]).group(1)
    return [float(x) for x in inner.split(",")]


def axis(ents, i):
    r = refs(ents[i])
    origin = point(ents, r[0])
    z = point(ents, r[1]) if len(r) > 1 else [0, 0, 1]
    x = point(ents, r[2]) if len(r) > 2 else [1, 0, 0]
    return origin, x, z


SKIP = {"CARTESIAN_POINT", "AXIS2_PLACEMENT_3D", "DIRECTION", "PLANE", "CYLINDRICAL_SURFACE",
        "CONICAL_SURFACE", "TOROIDAL_SURFACE", "SPHERICAL_SURFACE", "LINE", "CIRCLE", "ELLIPSE",
        "B_SPLINE_SURFACE_WITH_KNOTS", "B_SPLINE_CURVE_WITH_KNOTS", "STYLED_ITEM"}


def vertices(ents, root):
    """Vertex points of one solid (follows topology only, not surface placements)."""
    seen, stack, pts = set(), [root], []
    while stack:
        i = stack.pop()
        if i in seen or i not in ents:
            continue
        seen.add(i)
        b = ents[i]
        k = kind(b)
        if k == "VERTEX_POINT":
            pts.append(point(ents, refs(b)[0]))
        elif k in SKIP or (k == "" and ("B_SPLINE" in b or "RATIONAL" in b)):
            continue
        else:
            stack.extend(refs(b))
    return pts


def bbox(pts):
    return ([round(min(c), 3) for c in zip(*pts)], [round(max(c), 3) for c in zip(*pts)])


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    below = sys.argv[sys.argv.index("--below") + 1] if "--below" in sys.argv else None
    ents = load(path)
    units = sorted({m for b in ents.values() for m in re.findall(r"SI_UNIT\s*\(\s*([.\w$]+)\s*,\s*\.METRE\.", b)})
    print("length unit prefix:", units or "?", "(.MILLI. = mm)")
    for i, b in ents.items():
        if kind(b) == "PRODUCT":
            print("product:", b.split("'")[1] if "'" in b else b[:60])
        if kind(b) == "ITEM_DEFINED_TRANSFORMATION":
            a, c = refs(b)[:2]
            print("assembly transform: child placement", axis(ents, a), "-> parent", axis(ents, c))
    allpts = []
    for i, b in ents.items():
        if kind(b) in ("MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS"):
            pts = vertices(ents, i)
            if not pts:
                continue
            allpts += pts
            lo, hi = bbox(pts)
            if len(ents) < 20000 or max(h - l for l, h in zip(lo, hi)) > 2:
                print(f"solid #{i}: {len(pts)} vertices, box {lo} .. {hi}")
    if not allpts:
        sys.exit("no solids found")
    print("overall box:", *bbox(allpts))
    if below:
        ax = "xyz".index(below)
        low = [p for p in allpts if p[ax] < -0.5]
        groups = collections.defaultdict(list)
        others = [j for j in range(3) if j != ax]
        for p in low:
            groups[tuple(round(p[j] / 1.27) for j in others)].append(p)
        for key, pts in sorted(groups.items()):
            lo, hi = bbox(pts)
            centre = [round((lo[j] + hi[j]) / 2, 3) for j in others]
            print(f"below-board cluster near {[c * 1.27 for c in key]}: centre {centre}, box {lo} .. {hi}")


if __name__ == "__main__":
    main()
