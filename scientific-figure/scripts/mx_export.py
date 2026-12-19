"""Write one editable, uncompressed draw.io page from a resolved flowchart."""

import base64
from paths import _local
import zlib
from urllib.parse import quote
from pathlib import Path
import xml.etree.ElementTree as ET


_INK = "#17324D"
_PORT = {"L": (0, 0.5), "R": (1, 0.5), "T": (0.5, 0), "B": (0.5, 1)}
_SHAPE = {"rect": "rectangle", "round": "rectangle", "ellipse": "ellipse",
          "diamond": "rhombus", "image": "image", "text": "rectangle"}


def _style(**fields):
    # The draw.io style language uses semicolons as property separators.
    for key, value in fields.items():
        if ";" in str(value):
            raise ValueError(f"Invalid draw.io style value for {key}: {value!r}")
    return "".join(f"{k}={v};" for k, v in fields.items())


def _image_url(path):
    raw = Path(path).read_bytes()
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    else:
        raise ValueError(f"Expected a PNG or JPEG for draw.io: {path}")
    # In mxCell styles draw.io inserts the missing ';base64' on read.
    return "data:" + mime + "," + base64.b64encode(raw).decode("ascii")



def _stencil(n):
    """Draw.io custom shapes inherit the editable line and fill colors of each cell."""
    parts,w,h,fill,stroke,lw=_local(n)
    shape=ET.Element('shape',name=n['id'],w=str(w),h=str(h),aspect='variable',strokewidth='inherit')
    ET.SubElement(shape,'background')
    layer=ET.SubElement(shape,'foreground')
    ET.SubElement(layer,'linejoin',join='round')
    ET.SubElement(layer,'linecap',cap='round')
    pen=ET.SubElement(layer,'path')
    for points in parts:
        for j,(x,y) in enumerate(points):
            ET.SubElement(pen,'line' if j else 'move',x=str(round(x,4)),y=str(round(y,4)))
        if n.get('closed'):ET.SubElement(pen,'close')
    ET.SubElement(layer, 'stroke' if fill=='none' else ('fill' if stroke=='none' else 'fillstroke'))
    payload=quote(ET.tostring(shape,encoding='unicode'),safe='~()*!.-').encode('ascii')
    pack=zlib.compressobj(9,zlib.DEFLATED,-15)
    return 'stencil('+base64.b64encode(pack.compress(payload)+pack.flush()).decode('ascii')+')'

def _vertex(parent, node, cell_id, font):
    kind = node["kind"]
    fill = node.get("fill", "none")
    stroke = node.get("stroke", "none")
    image_style = {}
    if kind == "path":
        image_style=dict(flipH=0,flipV=0)
    elif kind == "image":
        image_style = dict(image=_image_url(node["path"]), imageAspect=0,
                           imageBackground=fill, imageBorder=stroke)
    # Plain labels preserve literal <, >, & and explicit line breaks. mxGraph's
    # native text uses a 1.2 line height. Avoid HTML wrapping and auto-sizing.
    style = _style(
        shape=_stencil(node) if kind=="path" else _SHAPE[kind], rounded=int(kind == "round"), html=0,
        fillColor=fill, strokeColor=stroke, strokeWidth=node.get("lw", 1.5),
        dashed=int(bool(node.get("dash"))), shadow=0, glass=0,
        whiteSpace="nowrap", overflow="visible", autosize=0, spacing=0,
        spacingTop=0, spacingBottom=0, spacingLeft=0, spacingRight=0,
        align=node.get("align", "center"), verticalAlign="middle",
        labelPosition="center", verticalLabelPosition="middle",
        fontFamily=node.get("font", font), fontSize=node.get("size", 22),
        fontColor=node.get("color", _INK), fontStyle=int(bool(node.get("bold")))+2*int(bool(node.get("italic"))),
        **image_style,
    )
    if kind=="text" and node.get("rotation"):
        style+=_style(rotation=float(node["rotation"]))
    if isinstance(node.get("dash"),list):
        style+=_style(dashPattern=" ".join(map(str,node["dash"])))
    if kind=="round":
        style+=_style(absoluteArcSize=1,arcSize=node.get("radius",12)*2)
    if node.get("members"):
        style="group;html=0;connectable=1;recursiveResize=1;"
    cell = ET.SubElement(parent, "mxCell", id=cell_id, parent="1", vertex="1",
                         value=node.get("text", ""), style=style)
    ET.SubElement(cell, "mxGeometry", x=str(node["x"]), y=str(node["y"]),
                  width=str(node["w"]), height=str(node["h"]), **{"as": "geometry"})


def _edge(parent, edge, cell_id, vertices):
    sx, sy = _PORT[edge["exit"]]
    tx, ty = _PORT[edge["entry"]]
    # Fixed normalized ports move with the vertices. Disable auto-routing so
    # the only intermediate vertices are exactly the requested bend points.
    style = _style(
        noEdgeStyle=1, edgeStyle="none", rounded=0, curved=0, html=0,
        exitX=sx, exitY=sy, exitPerimeter=0, entryX=tx, entryY=ty, entryPerimeter=0,
        startArrow="none", endArrow="block" if edge.get("arrow", True) else "none",
        endFill=1, strokeColor=edge.get("color", _INK), strokeWidth=edge.get("lw", 2),
        dashed=int(bool(edge.get("dash"))),
    )
    if isinstance(edge.get("dash"),list):
        style+=_style(dashPattern=" ".join(map(str,edge["dash"])))
    cell = ET.SubElement(parent, "mxCell", id=cell_id, parent="1", edge="1",
                         source=vertices[str(edge["source"])],
                         target=vertices[str(edge["target"])], style=style)
    geo = ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
    if edge.get("via"):
        points = ET.SubElement(geo, "Array", {"as": "points"})
        for x, y in edge["via"]:
            ET.SubElement(points, "mxPoint", x=str(x), y=str(y))


def export(spec, out_path):
    """Save a .drawio file. The caller supplies the output directory."""
    mxfile = ET.Element("mxfile", host="app.diagrams.net", compressed="false")
    page = ET.SubElement(mxfile, "diagram", id="flowchart", name=spec.get("name") or "Page-1")
    model = ET.SubElement(
        page, "mxGraphModel", dx="0", dy="0", grid="0", gridSize="10", guides="1",
        tooltips="1", connect="1", arrows="1", fold="1", page="1", pageScale="1",
        pageWidth=str(spec.get("width", 1600)), pageHeight=str(spec.get("height", 900)),
        background="#FFFFFF", math="0", shadow="0",
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")
    used = {"0", "1"}

    def allocate(key):
        # mxGraph reserves 0 and 1, and edges and nodes share an ID space.
        while key in used:
            key = "_" + key
        used.add(key)
        return key

    vertices = {}
    font = spec.get("font", "Microsoft YaHei")
    for node in spec.get("nodes", []):
        key = str(node["id"])
        if key in vertices:
            raise ValueError(f"Duplicate node ID: {key}")
        vertices[key] = allocate(key)
        _vertex(root, node, vertices[key], font)
    cells={c.get("id"):c for c in root}
    for group in spec["nodes"]:
        for name in group.get("members",[]):
            cell=cells[vertices[name]]
            cell.set("parent",vertices[group["id"]])
            geom=cell.find("mxGeometry")
            for k in ("x","y"): geom.set(k,str(float(geom.get(k))-group[k]))
    for edge in spec.get("edges", []):
        _edge(root, edge, allocate(str(edge["id"])), vertices)
    ET.ElementTree(mxfile).write(out_path, encoding="utf-8", xml_declaration=False)
