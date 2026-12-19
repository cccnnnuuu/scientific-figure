"""Render the same multi-part path in a PowerPoint slide and a draw.io cell."""

import base64
from xml.etree import ElementTree as ET


_EMU = 9525  # 914400 EMU per inch, 96 pixels per inch


def _local(n):
    """Keep the supplied box, including any padding, as the local canvas."""
    left, top = n["x"], n["y"]
    parts = [[(x - left, y - top) for x, y in part] for part in n["parts"] if part]
    if not parts:
        raise ValueError(f"Empty path: {n['id']}")
    width, height = max(n["w"], 1 / _EMU), max(n["h"], 1 / _EMU)
    fill, stroke, lw = n.get("fill", "none"), n.get("stroke", "none"), n.get("lw", 1.5)
    return parts, width, height, fill, stroke if lw > 0 else "none", lw


def ppt_path(sl, n):
    """Append a single native, node-editable PowerPoint freeform to sl."""
    from lxml import etree
    from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
    from pptx.oxml.ns import qn

    def add(parent, tag, **attrs):
        return etree.SubElement(parent, qn("a:" + tag), **attrs)

    def paint(parent, color):
        if color == "none":
            add(parent, "noFill")
        else:
            add(add(parent, "solidFill"), "srgbClr", val=color.lstrip("#").upper())

    parts, w, h, fill, stroke, lw = _local(n)
    box = [round(v * _EMU) for v in (n["x"], n["y"], w, h)]
    shape = sl.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, *box)
    shape.name = str(n["id"])
    sp = shape._element
    for name in ("p:style", "p:txBody"):
        child = sp.find(qn(name))
        if child is not None:
            sp.remove(child)
    props = sp.spPr
    props.remove(props.find(qn("a:prstGeom")))
    geom = add(props, "custGeom")
    for name in ("avLst", "gdLst", "ahLst"):
        add(geom, name)

    # Keep the same T, L, B, R connection indices as ordinary rectangles.
    sites = add(geom, "cxnLst")
    for angle, x, y in ((270, "hc", "t"), (180, "l", "vc"),
                        (90, "hc", "b"), (0, "r", "vc")):
        add(add(sites, "cxn", ang=str(angle * 60000)), "pos", x=x, y=y)
    add(geom, "rect", l="l", t="t", r="r", b="b")
    path = add(add(geom, "pathLst"), "path", w=str(box[2]), h=str(box[3]),
               fill="none" if fill == "none" else "norm",
               stroke="0" if stroke == "none" else "1", extrusionOk="0")
    for part in parts:
        for i, (x, y) in enumerate(part):
            op = add(path, "moveTo" if i == 0 else "lnTo")
            add(op, "pt", x=str(round(x * _EMU)), y=str(round(y * _EMU)))
        if n.get("closed"):
            add(path, "close")

    paint(props, fill)
    line = add(props, "ln", w=str(max(0, round(lw * _EMU))), cap="flat")
    paint(line, stroke)
    if stroke != "none" and n.get("dash"):
        add(add(line, "custDash"), "ds", d="400000", sp="300000")
    add(line, "round")
    add(props, "effectLst")
    return shape


def mx_image(n):
    """Return the base64 SVG in draw.io's semicolon-free image notation."""
    def num(v):
        return f"{v:.6f}".rstrip("0").rstrip(".")

    parts, w, h, fill, stroke, lw = _local(n)
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                     width=num(w), height=num(h), viewBox=f"0 0 {num(w)} {num(h)}",
                     preserveAspectRatio="none")
    commands = []
    for part in parts:
        commands.append("M" + " L".join(f"{num(x)},{num(y)}" for x, y in part))
        if n.get("closed"):
            commands.append("Z")
    path = ET.SubElement(svg, "path", d=" ".join(commands), fill=fill, stroke=stroke)
    if stroke != "none":
        path.set("stroke-width", num(lw))
        path.set("stroke-linecap", "butt")
        path.set("stroke-linejoin", "round")
        if n.get("dash"):
            path.set("stroke-dasharray", f"{num(4 * lw)} {num(3 * lw)}")
    payload = base64.b64encode(ET.tostring(svg, encoding="utf-8")).decode("ascii")
    return "data:image/svg+xml," + payload
