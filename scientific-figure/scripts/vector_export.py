"""Export one pixel-coordinate flowchart to editable SVG and vector PDF.

Only image nodes are raster images. PDF text uses subset-embedded TrueType
fonts. On systems without the Windows fonts set FLOW_FONT and FLOW_FONT_BOLD
to paths of fonts covering the characters used in the diagram. Their optional
zero-based TTC indices are FLOW_FONT_INDEX and FLOW_FONT_BOLD_INDEX.
"""
from __future__ import annotations

import base64
import math
import os
import struct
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
from reportlab.pdfbase.ttfonts import TTFont, TTFError
from reportlab.pdfgen.canvas import Canvas

if __package__:
    from .font_probe import check_sfnt, env_index
else:
    from font_probe import check_sfnt, env_index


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
def _register(filename, index=0):
    filename = str(filename)
    check_sfnt(filename, index)
    identity = filename if index == 0 else f"{filename}#{index}"
    key = "Flow_" + sha256(identity.encode("utf-8")).hexdigest()[:16]
    try:
        face = TTFont(key, filename, subfontIndex=index)
        pdfmetrics.registerFont(face)
    except (TTFError, ValueError, IndexError, KeyError, struct.error) as exc:
        raise ValueError(f"ReportLab 无法加载字体 {filename}（字库索引 {index}）。"
                         f"请检查文件和 TrueType 字形表。{exc}") from exc
    face.flow_index = index
    face.flow_filename = filename
    face.flow_source = f"{filename}（字库索引 {index}）"
    return face


def _configured(variable):
    path = Path(os.environ[variable]).expanduser().resolve()
    index = env_index(variable)
    if not path.is_file():
        raise FileNotFoundError(f"{variable} 指定的字体不存在或不是文件 {path}（字库索引 {index}）。"
                                f"请修正 {variable} 或取消该变量。")
    return str(path), index


def _font_source(family, bold, italic=False):
    """Return the actual file and zero-based face index for measurement and export."""
    variable = "FLOW_FONT_BOLD" if bold else "FLOW_FONT"
    if os.environ.get(variable):
        return _configured(variable)
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    filename = WINDOWS_FONTS.get(family.casefold(), WINDOWS_FONTS["microsoft yahei"])[int(bold)]
    if italic:
        stem={"arial":"arial","times new roman":"times"}.get(family.casefold())
        if stem and (win/(stem+("bi" if bold else "i")+".ttf")).is_file():
            filename=stem+("bi" if bold else "i")+".ttf"
    if (win / filename).is_file():
        return str((win / filename).resolve()), 0
    if bold and os.environ.get("FLOW_FONT"):
        return _configured("FLOW_FONT")
    raise FileNotFoundError(f"Missing font for {family}. 请设置 FLOW_FONT 和 FLOW_FONT_BOLD，"
                            "分别指定覆盖所用字符的常规和粗体 TrueType 字体。")


def _font(family, bold, italic=False):
    return _register(*_font_source(family, bold, italic))


def _runs(line, family, bold, size, italic=False):
    """Use a CJK fallback for mixed Chinese/Latin labels in Arial or Times."""
    face = _font(family, bold, italic)
    for present, chars in groupby(line, lambda ch: ord(ch) in face.face.charWidths):
        text = "".join(chars)
        font = face
        if not present and family.casefold() not in ("microsoft yahei", "微软雅黑"):
            try:
                font = _font(DEFAULT_FONT, bold)
            except FileNotFoundError:
                # No system CJK fallback. Report the original face's missing characters.
                pass
        missing = {c for c in text if ord(c) not in font.face.charWidths}
        if missing:
            sources = face.flow_source
            if font is not face:
                sources += " 和 " + font.flow_source
            glyphs = ", ".join(f"{ch!r} U+{ord(ch):04X}" for ch in sorted(missing))
            raise ValueError(f"字体 {sources} 缺少字形 {glyphs}。请为 FLOW_FONT 和 FLOW_FONT_BOLD "
                             "选择包含这些字符的 TrueType 字体或调整对应字库索引。")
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
        initial = next((_font(n.get("font") or self.family, bool(n.get("bold")),
                               n.get("italic",False)).fontName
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
