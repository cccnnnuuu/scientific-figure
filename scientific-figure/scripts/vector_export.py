"""Export one pixel-coordinate flowchart to editable SVG and vector PDF.

Only image nodes are raster images. PDF text uses subset-embedded TrueType
fonts. On systems without the Windows fonts set FLOW_FONT and FLOW_FONT_BOLD
to paths of fonts covering the characters used in the diagram.
"""
from __future__ import annotations

import base64
import math
import os
import xml.etree.ElementTree as ET
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from itertools import groupby
from pathlib import Path

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


DEFAULT_FONT = "Microsoft YaHei"
INK = "#17324D"
PT_PER_PX = 72 / 96
WINDOWS_FONTS = {
    "microsoft yahei": ("msyh.ttc", "msyhbd.ttc"),
    "微软雅黑": ("msyh.ttc", "msyhbd.ttc"),
    "arial": ("arial.ttf", "arialbd.ttf"),
    "times new roman": ("times.ttf", "timesbd.ttf"),
}


def _num(value):
    return f"{value:.5f}".rstrip("0").rstrip(".") or "0"


def _points(points):
    return " ".join(f"{_num(x)},{_num(y)}" for x, y in points)


@lru_cache(maxsize=32)
def _register(filename):
    key = "Flow_" + sha256(filename.encode("utf-8")).hexdigest()[:16]
    face = TTFont(key, filename, subfontIndex=0)
    pdfmetrics.registerFont(face)
    return face


def _font(family, bold, italic=False):
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    filename = WINDOWS_FONTS.get(family.casefold(), WINDOWS_FONTS["microsoft yahei"])[int(bold)]
    if italic:
        stem={"arial":"arial","times new roman":"times"}.get(family.casefold())
        if stem and (win/(stem+("bi" if bold else "i")+".ttf")).is_file():
            filename=stem+("bi" if bold else "i")+".ttf"
    candidates = [os.environ.get("FLOW_FONT_BOLD" if bold else "FLOW_FONT"),
                  win / filename, os.environ.get("FLOW_FONT")]
    for path in candidates:
        if path and Path(path).is_file():
            return _register(str(Path(path).resolve()))
    raise FileNotFoundError(f"Missing font for {family}. Set FLOW_FONT and FLOW_FONT_BOLD to TrueType files.")


def _runs(line, family, bold, size, italic=False):
    """Use a CJK fallback for mixed Chinese/Latin labels in Arial or Times."""
    face = _font(family, bold, italic)
    for present, chars in groupby(line, lambda ch: ord(ch) in face.face.charWidths):
        text = "".join(chars)
        font = face if present else _font(DEFAULT_FONT, bold)
        missing = {c for c in text if ord(c) not in font.face.charWidths}
        if missing:
            raise ValueError(f"Missing font glyphs {sorted(missing)}. Select a suitable FLOW_FONT.")
        yield font.fontName, text, pdfmetrics.stringWidth(text, font.fontName, size)


class _Diagram:
    def __init__(self, spec, pdf_path, width_mm=None):
        w, h = spec["width"], spec["height"]
        scale = width_mm*72/25.4/w if width_mm else PT_PER_PX
        self.h = h
        self.family = spec.get("font") or DEFAULT_FONT
        self.root = ET.Element("svg", {
            "xmlns": "http://www.w3.org/2000/svg",
            "xmlns:xlink": "http://www.w3.org/1999/xlink",
            "width": _num(w), "height": _num(h), "viewBox": f"0 0 {_num(w)} {_num(h)}",
        })
        if width_mm:
            self.root.set("width", _num(width_mm)+"mm")
            self.root.set("height", _num(width_mm*h/w)+"mm")
        title = spec.get("name", "")
        ET.SubElement(self.root, "title").text = title
        ET.SubElement(self.root, "rect", width="100%", height="100%", fill="#FFFFFF")
        # An embedded TrueType initial font avoids a redundant unembedded
        # Helvetica resource in ReportLab's default PDF page preamble.
        initial = next((_font(n.get("font") or self.family, bool(n.get("bold"))).fontName
                        for n in spec["nodes"] if n.get("text")), None)
        self.pdf = p = Canvas(str(pdf_path), pagesize=(w * scale, h * scale),
                              pageCompression=1, invariant=1, initialFontName=initial)
        p.setTitle(title)
        p.setAuthor("")
        p.scale(scale, scale)
        p.setFillColor(HexColor("#FFFFFF"))
        p.rect(0, 0, w, h, fill=1, stroke=0)
        p.setLineJoin(1)

    def style(self, fill, stroke, lw, dashed):
        """Apply identical paint to the next PDF object and its SVG counterpart."""
        p = self.pdf
        attrs = {"fill": fill, "stroke": stroke}
        do_fill = fill != "none"
        do_stroke = stroke != "none" and lw > 0
        if do_fill:
            p.setFillColor(HexColor(fill))
        if do_stroke:
            p.setStrokeColor(HexColor(stroke))
            p.setLineWidth(lw)
            attrs.update({"stroke-width": _num(lw), "stroke-linejoin": "round"})
            if dashed:
                rhythm = dashed if isinstance(dashed,list) else [4,3]
                attrs["stroke-dasharray"] = " ".join(_num(r*lw) for r in rhythm)
                p.setDash([r*lw for r in rhythm])
            else:
                p.setDash()
        else:
            attrs["stroke"] = "none"
        return attrs, {"stroke": int(do_stroke), "fill": int(do_fill)}

    def poly(self, group, pts, fill="none", stroke="none", lw=0, dash=False, closed=True):
        attrs, paint = self.style(fill, stroke, lw, dash)
        ET.SubElement(group, "polygon" if closed else "polyline", points=_points(pts), **attrs)
        path = self.pdf.beginPath()
        path.moveTo(pts[0][0], self.h - pts[0][1])
        for x, y in pts[1:]:
            path.lineTo(x, self.h - y)
        if closed:
            path.close()
        self.pdf.drawPath(path, **paint)

    def label(self, group, node):
        text = node.get("text")
        if not text:
            return
        family = node.get("font") or self.family
        bold, size = bool(node.get("bold", False)), node.get("size", 22)
        color = node.get("color", INK)
        anchor, fraction = {"left": ("start", 0), "center": ("middle", .5),
                            "right": ("end", 1)}[node.get("align", "center")]
        x = node["x"] + fraction * node["w"]
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        cy = node["y"] + node["h"] / 2
        line_height = 1.2 * size
        first = cy - (len(lines) - 1) * line_height / 2 + .35 * size
        fonts = family + (", Microsoft YaHei" if family != DEFAULT_FONT else "") + ", sans-serif"
        element = ET.SubElement(group, "text", {
            "font-family": fonts, "font-size": _num(size), "font-weight": "700" if bold else "400",
            "fill": color, "text-anchor": anchor, "xml:space": "preserve",
        })
        if node.get("italic"):
            element.set("font-style","italic")
        self.pdf.setFillColor(HexColor(color))
        for i, line in enumerate(lines):
            y = first + i * line_height
            ET.SubElement(element, "tspan", x=_num(x), y=_num(y)).text = line
            runs = list(_runs(line, family, bold, size, node.get("italic",False)))
            left = x - fraction * sum(width for _, _, width in runs)
            for face, string, width in runs:
                self.pdf.setFont(face, size)
                self.pdf.drawString(left, self.h - y, string)
                left += width

    def image(self, group, path, bounds):
        data = Path(path).read_bytes()
        with Image.open(BytesIO(data)) as im:
            if im.format not in ("PNG", "JPEG"):
                raise ValueError(f"Only PNG and JPEG images are supported: {path}")
            mime = Image.MIME[im.format]
            im.verify()
        x, y, w, h = bounds
        payload = base64.b64encode(data).decode("ascii")
        ET.SubElement(group, "image", {
            "x": _num(x), "y": _num(y), "width": _num(w), "height": _num(h),
            "preserveAspectRatio": "none", "xlink:href": f"data:{mime};base64,{payload}",
        })
        self.pdf.drawImage(ImageReader(BytesIO(data)), x, self.h-y-h, w, h, mask="auto")

    def node(self, node):
        group = ET.SubElement(self.root, "g", id=str(node["id"]))
        kind = node["kind"]
        x, y, w, h = bounds = tuple(node[k] for k in ("x", "y", "w", "h"))
        fill, stroke = node.get("fill", "none"), node.get("stroke", "none")
        lw, dash = node.get("lw", 1.5), node.get("dash", False)
        if kind == "path":
            for part in node["parts"]:
                self.poly(group,part,fill,stroke,lw,dash,node.get("closed",False))
        elif kind == "diamond":
            self.poly(group, [(x+w/2, y), (x+w, y+h/2), (x+w/2, y+h), (x, y+h/2)],
                      fill, stroke, lw, dash)
        elif kind == "ellipse":
            attrs, paint = self.style(fill, stroke, lw, dash)
            ET.SubElement(group, "ellipse", cx=_num(x+w/2), cy=_num(y+h/2),
                          rx=_num(w/2), ry=_num(h/2), **attrs)
            self.pdf.ellipse(x, self.h-y-h, x+w, self.h-y, **paint)
        elif kind in ("rect", "round", "text", "image"):
            if kind == "image":
                if fill != "none":
                    self.poly(group, [(x,y), (x+w,y), (x+w,y+h), (x,y+h)], fill=fill)
                self.image(group, node["path"], bounds)
                fill = "none"
            if fill != "none" or stroke != "none":
                attrs, paint = self.style(fill, stroke, lw, dash)
                radius = min(node.get("radius", 12), w/2, h/2) if kind == "round" else 0
                ET.SubElement(group, "rect", x=_num(x), y=_num(y), width=_num(w),
                              height=_num(h), rx=_num(radius), **attrs)
                self.pdf.roundRect(x, self.h-y-h, w, h, radius, **paint)
        else:
            raise ValueError(f"Unsupported node kind: {kind}")
        angle = float(node.get("rotation",0)) if kind=="text" else 0
        if angle:
            cx,cy=x+w/2,y+h/2
            group.set("transform",f"rotate({_num(angle)} {_num(cx)} {_num(cy)})")
            self.pdf.saveState()
            self.pdf.translate(cx,self.h-cy)
            self.pdf.rotate(-angle)
            self.pdf.translate(-cx,cy-self.h)
        self.label(group, node)
        if angle:
            self.pdf.restoreState()

    def edge(self, edge):
        group = ET.SubElement(self.root, "g", id=str(edge["id"]))
        pts = [p for p, _ in groupby(edge["points"])]
        if len(pts) < 2:
            raise ValueError(f"Edge {edge['id']} has no length")
        color, lw = edge.get("color", INK), edge.get("lw", 2)
        tip = None
        if edge.get("arrow", True):
            x, y = pts[-1]
            dx, dy = x - pts[-2][0], y - pts[-2][1]
            length = math.hypot(dx, dy)
            scale = min(length, max(8, 4*lw)) / length
            dx, dy = dx * scale, dy * scale
            tip = [(x, y), (x-dx-.4*dy, y-dy+.4*dx), (x-dx+.4*dy, y-dy-.4*dx)]
            pts[-1] = (x-.6*dx, y-.6*dy)
        self.poly(group, pts, stroke=color, lw=lw, dash=edge.get("dash", False), closed=False)
        if tip:
            self.poly(group, tip, fill=color)


def export(spec, svg_path, pdf_path, width_mm=None):
    """Render the spec in drawing order. Edge points include both endpoints."""
    svg_path, pdf_path = Path(svg_path), Path(pdf_path)
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    scene = _Diagram(spec, pdf_path, width_mm)
    for node in spec["nodes"]:
        scene.node(node)
    for edge in spec.get("edges", []):
        scene.edge(edge)
    scene.pdf.showPage()
    scene.pdf.save()
    # Group whole subfigures without altering the individual paths or the text.
    by_id = {el.get("id"): el for el in scene.root if el.get("id")}
    for node in spec["nodes"]:
        if node.get("members"):
            parent = by_id[node["id"]]
            for name in node["members"]:
                child = by_id[name]
                scene.root.remove(child)
                parent.append(child)
    ET.ElementTree(scene.root).write(svg_path, encoding="utf-8", xml_declaration=True)
