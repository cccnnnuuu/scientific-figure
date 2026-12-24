"""Typeset a small JSON expression tree for the diagram exporters and Office Math.

Use expand(spec) before render.read(), then native(path, spec) on the verified
single-slide presentation. Formulas are top-level nodes because the exporters
allow one grouping level. In a row a sum takes the following item as its
operand. Use a nested row for a compound operand. "hat" denotes an overbar,
"accent" a circumflex. Set italic=true on a formula for italic text.
"""
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from lxml import etree as ET
from PIL import ImageFont
from reportlab.pdfbase import pdfmetrics

from vector_export import _runs


_FONT = "Times New Roman"


@dataclass
class _Box:
    # Local coordinates are relative to the baseline. A mark is
    # (text, x, baseline, width, em), or (None, x, center, width, thickness).
    # An empty text marker is a peaked rule with a rise of three pen widths.
    width: float
    top: float
    bottom: float
    marks: list


def _combine(*children):
    return _Box(max(x + b.width for b, x, y in children),
                min(y + b.top for b, x, y in children),
                max(y + b.bottom for b, x, y in children),
                [(text, x + dx, y + dy, w, s)
                 for b, x, y in children for text, dx, dy, w, s in b.marks])


@lru_cache(maxsize=12)
def _face(font_name):
    font = pdfmetrics.getFont(font_name)
    return ImageFont.truetype(str(font.face.filename), 512, index=getattr(font, "flow_index", 0))


def _text(text, size, italic):
    # Use the PDF exporter's exact advances and selected fallback fonts.
    width = top = bottom = 0.
    for name, run, advance in _runs(text, _FONT, True, size, italic=italic):
        _, t, _, b = _face(name).getbbox(run, anchor="ls")
        top, bottom = min(top, size*t/512), max(bottom, size*b/512)
        width += advance
    marks = [(text, 0., 0., width, size)] if text.strip() else []
    return _Box(width, top, bottom, marks)


def _rule(width, size, peaked=False):
    thickness = .055 * size
    rise = 3*thickness if peaked else 0
    return _Box(width, -thickness/2-rise, thickness/2,
                [("" if peaked else None, 0., 0., width, thickness)])


def _layout(expr, em, italic):
    if isinstance(expr, str) or (type(expr) in (int, float) and isfinite(expr)):
        if any(ord(ch) < 32 for ch in str(expr)):
            raise ValueError("formula literals must be single-line text")
        return _text(str(expr), em, italic)
    if isinstance(expr, list) and expr:
        row, x = [], 0.
        for item in expr:
            child = _layout(item, em, italic)
            row.append((child, x, 0.))
            x += child.width
        return _combine(*row)
    if not isinstance(expr, dict):
        raise ValueError("expected a literal, nonempty row or formula object")
    keys = set(expr)
    if "base" in keys and keys <= {"base", "sub", "sup"}:
        base = _layout(expr["base"], em, italic)
        children = [(base, 0., 0.)]
        x = base.width + .025*em
        if "sup" in expr:
            sup = _layout(expr["sup"], .7*em, italic)
            children.append((sup, x, min(-.43*em, base.top+.25*em)-sup.bottom))
        if "sub" in expr:
            sub = _layout(expr["sub"], .7*em, italic)
            y = max(.25*em, base.bottom+.07*em, -.28*em-sub.top)
            children.append((sub, x, y))
        return _combine(*children)
    if keys in ({"hat"}, {"accent"}):
        peaked = "accent" in expr
        base = _layout(next(iter(expr.values())), em, italic)
        width = min(.45*em, .9*base.width) if peaked else base.width
        rule = _rule(width, em, peaked)
        return _combine((base, 0., 0.), (rule, (base.width-width)/2, base.top-.11*em))
    if keys in ({"frac"}, {"sum"}):
        op, pair = next(iter(expr.items()))
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(f"{op} requires two expressions")
        if op == "frac":
            upper, lower = (_layout(e, .9*em, italic) for e in pair)
            middle = _rule(max(upper.width, lower.width)+.25*em, em)
        else:
            lower, upper = (_layout(e, .64*em, italic) for e in pair)
            middle = _text("∑", 1.27*em, italic)
        w = max(upper.width, middle.width, lower.width)
        y = -.29*em - (middle.top+middle.bottom)/2
        gap = .105*em
        return _combine((upper, (w-upper.width)/2, y+middle.top-gap-upper.bottom),
                        (middle, (w-middle.width)/2, y),
                        (lower, (w-lower.width)/2, y+middle.bottom+gap-lower.top))
    raise ValueError("unsupported formula object: " + str(sorted(keys)))


def _fit(node):
    """Return the final px/em and the marks centered about the given frame."""
    try:
        italic = node.get("italic", False)
        if not isinstance(italic, bool):
            raise ValueError("italic must be true or false")
        box = _layout(node["expr"], 1., italic)
        w, h, size = node["w"], node["h"], node.get("size", 20)
        if (not all(isfinite(v) and v > 0 for v in (w, h, size))
                or not any(t for t, *_ in box.marks)
                or any(a <= 0 for _, _, _, a, _ in box.marks)):
            raise ValueError("expected visible content and positive dimensions")
        # vector_export positions each baseline .35 em below its text-box center.
        top = min([box.top] + [y - (s*.93 if t else s/2) for t, _, y, _, s in box.marks])
        bottom = max([box.bottom] + [y + (s*.23 if t else s/2) for t, _, y, _, s in box.marks])
        scale = min(size, w/(box.width+.08), h/(bottom-top))
        if any(t and s*scale*.75 < 1 for t, _, _, _, s in box.marks):
            raise ValueError("formula text would be smaller than PowerPoint's 1 pt minimum")
        x0 = node["x"] + (w-box.width*scale)/2
        y0 = node["y"] + (h-(top+bottom)*scale)/2
        return scale, [(t, x0+x*scale, y0+y*scale, a*scale, s*scale)
                       for t, x, y, a, s in box.marks]
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"Formula {node['id']}: {exc}") from exc


def expand(spec):
    """Produce a new diagram with one editable text/path group per formula."""
    out = deepcopy(spec)
    nodes, out["nodes"] = out["nodes"], []
    used = {n["id"] for n in nodes + out.get("edges", [])}
    members = {key for n in nodes for key in n.get("members", [])}
    for node in nodes:
        if node["kind"] != "formula":
            out["nodes"].append(node)
            continue
        key = node["id"]
        if key in members or node.get("members"):
            raise ValueError(f"Formula {key} must be a standalone node")
        _, marks = _fit(node)
        color = node.get("color", "#111111")
        frame = {k: node[k] for k in ("x", "y", "w", "h")}
        # The transparent first child fixes the union of the members to the
        # original frame even when there is padding around the expression.
        parts = [dict(kind="rect", **frame)]
        for text, x, y, width, size in marks:
            if not text:
                rise = 3*size if text == "" else 0.
                line = [[x, y], [x+width, y]]
                if rise:
                    line.insert(1, [x+width/2, y-rise])
                parts.append(dict(kind="path", x=x, y=max(frame["y"], y-size/2-rise),
                                  w=width, h=size+rise, parts=[line], stroke=color, lw=size))
            else:
                parts.append(dict(kind="text", x=x, y=max(frame["y"], y-.93*size),
                                  w=width, h=1.16*size, text=text, size=size,
                                  color=color, font=_FONT, bold=True, italic=node.get("italic", False)))
        for i, part in enumerate(parts):
            name = f"{key}.math{i}"
            while name in used:
                name = "_" + name
            used.add(name)
            part["id"] = name
        out["nodes"].extend(parts)
        out["nodes"].append(dict(kind="rect", id=key, **frame, members=[p["id"] for p in parts]))
    return out


_NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "a14": "http://schemas.microsoft.com/office/drawing/2010/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
}


def _q(name):
    prefix, tag = name.split(":")
    return f"{{{_NS[prefix]}}}{tag}"


def _add(parent, name, **attrs):
    return ET.SubElement(parent, _q(name), attrs)


class _OfficeMath:
    def __init__(self, node, group):
        self.node = node
        self.group = group
        # Capture the resolved theme color from the already exported text.
        frame = group.find("p:sp/p:nvSpPr/p:cNvPr", _NS)
        color = group.find(".//a:rPr/a:solidFill/a:srgbClr", _NS)
        expected = node["id"] + ".math0"
        if (color is None or frame is None
                or frame.get("name", "").lstrip("_") != expected.lstrip("_")):
            raise ValueError("Unexpected PowerPoint group for formula: " + node["id"])
        self.color = color.get("val")
        scale = node.get('office_scale',1)
        if type(scale) not in (int,float) or not .5 <= scale <= 1.5:
            raise ValueError('office_scale must be between 0.5 and 1.5')
        self.size = _fit(node)[0] * 75 * scale  # hundredths of a point

    def _font(self, parent, tag="a:rPr", font="Cambria Math", factor=1.):
        italic = self.node.get("italic", False) and font == _FONT
        props = _add(parent, tag, lang="en-US", sz=str(max(100,round(self.size*factor))),
                     b="1", i=str(int(italic)))
        _add(_add(props, "a:solidFill"), "a:srgbClr", val=self.color)
        _add(props, "a:latin", typeface=font)

    def _math(self, parent, expr, operand=None, factor=1.):
        if isinstance(expr, list):
            items = iter(expr)
            for item in items:
                arg = next(items, None) if isinstance(item, dict) and "sum" in item else None
                self._math(parent, item, arg, factor)
            return
        if not isinstance(expr, dict):
            run = _add(parent, "m:r")
            _add(_add(run, "m:rPr"), "m:nor")
            self._font(run, font=_FONT, factor=factor)
            text = _add(run, "m:t")
            text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            text.text = str(expr)
            return
        attrs = {}
        if "base" in expr:
            slots = [k for k in ("sub", "sup") if k in expr]
            if not slots:
                self._math(parent, expr["base"],factor=factor)
                return
            tag = "s" + "".join(slot.title() for slot in slots)
            args = [("e", expr["base"])] + [(k, expr[k]) for k in slots]
        elif "frac" in expr:
            tag, attrs = "f", {"type": "bar"}
            args = zip(("num", "den"), expr["frac"])
        elif "hat" in expr:
            tag, attrs, args = "bar", {"pos": "top"}, [("e", expr["hat"])]
        elif "accent" in expr:
            tag, attrs, args = "acc", {"chr": "\u0302"}, [("e", expr["accent"])]
        else:
            lo, hi = expr["sum"]
            tag, attrs = "nary", {"chr": "∑", "limLoc": "undOvr", "grow": "0",
                                  "subHide": str(int(lo == "")), "supHide": str(int(hi == ""))}
            args = [("sub", lo), ("sup", hi), ("e", operand if operand is not None else "\u200b")]
        obj = _add(parent, "m:" + tag)
        props = _add(obj, "m:" + tag + "Pr")
        for k, v in attrs.items():
            _add(props, "m:" + k).set(_q("m:val"), v)
        self._font(_add(props, "m:ctrlPr"),factor=factor)
        for name, value in args:
            # A sized normal-text run inside Office Math can retain full size
            # in script positions. Specify the child size for each level.
            ratio = {"sub":.76, "sup":.76, "num":.91, "den":.91}.get(name,1.)
            self._math(_add(obj, "m:" + name), value, factor=factor*ratio)

    def replace(self):
        alt = ET.Element(_q("mc:AlternateContent"), nsmap=_NS)
        sp = _add(_add(alt, "mc:Choice", Requires="a14"), "p:sp")
        nv = _add(sp, "p:nvSpPr")
        nv.append(deepcopy(self.group.find("p:nvGrpSpPr/p:cNvPr", _NS)))
        _add(nv, "p:cNvSpPr", txBox="1")
        _add(nv, "p:nvPr")
        props = _add(sp, "p:spPr")
        xf = _add(props, "a:xfrm")
        for tag in ("a:off", "a:ext"):
            xf.append(deepcopy(self.group.find("p:grpSpPr/a:xfrm/" + tag, _NS)))
        _add(_add(props, "a:prstGeom", prst="rect"), "a:avLst")
        _add(props, "a:noFill")
        _add(_add(props, "a:ln"), "a:noFill")
        body = _add(sp, "p:txBody")
        _add(_add(body, "a:bodyPr", wrap="none", anchor="ctr",
                  lIns="0", rIns="0", tIns="0", bIns="0"), "a:noAutofit")
        _add(body, "a:lstStyle")
        paragraph = _add(body, "a:p")
        pp = _add(paragraph, "a:pPr", algn="ctr")
        for name in ("a:spcBef", "a:spcAft"):
            _add(_add(pp, name), "a:spcPts", val="0")
        self._font(pp, "a:defRPr")
        math = _add(_add(paragraph, "a14:m"), "m:oMathPara")
        _add(_add(math, "m:oMathParaPr"), "m:jc").set(_q("m:val"), "center")
        self._math(_add(math, "m:oMath"), self.node["expr"])
        self._font(paragraph, "a:endParaRPr")
        self.group.getparent().replace(self.group, alt)
        # A visible fallback group may be painted on top of the native equation
        # by readers which flatten both branches. Keep one representation per file.
        _add(alt, "mc:Fallback")


def native(pptx_path, original_spec):
    """Replace formula groups with Office Math. For grouped text, skip this step."""
    formulas = [n for n in original_spec["nodes"] if n["kind"] == "formula"]
    if not formulas:
        return
    path = Path(pptx_path)
    slide = "ppt/slides/slide1.xml"
    tmp = NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp, ZipFile(path) as src:
            root = ET.fromstring(src.read(slide))
            groups = {g.find("p:nvGrpSpPr/p:cNvPr", _NS).get("name"): g
                      for g in root.findall("p:cSld/p:spTree/p:grpSp", _NS)}
            for node in formulas:
                if node["id"] not in groups:
                    raise ValueError("Missing PowerPoint formula group: " + node["id"])
                _OfficeMath(node, groups.pop(node["id"])).replace()
            xml = ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)
            with ZipFile(tmp, "w") as dest:
                for entry in src.infolist():
                    dest.writestr(entry, xml if entry.filename == slide else src.read(entry))
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
