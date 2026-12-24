"""Fit the editable slide to a destination before copy/paste. Units are 96 dpi."""
import math
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile

EMU = 9525
SIZES = {"wide": (1280, 720), "standard": (960, 720)}


def add_args(parser):
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--pptx-like", type=Path, help="Read only the destination PPTX page size")
    g.add_argument("--pptx-size", choices=["source", *SIZES], help="Editable slide size, independent of PDF")
    parser.add_argument("--pptx-margin", type=float, help="Inset on all four sides, in mm")


def page_size(path):
    """No Office automation, template import, external-link resolution or extraction."""
    try:
        with ZipFile(path) as z:
            f = z.getinfo("ppt/presentation.xml")
            if f.file_size > 16_000_000:
                raise ValueError("Invalid PowerPoint manifest length")
            size = ET.fromstring(z.read(f)).find("{*}sldSz")
            if size is None:
                raise ValueError("Missing slide size")
            return tuple(int(size.get(k)) / EMU for k in ("cx", "cy"))
    except (KeyError, OSError, TypeError, BadZipFile, ET.ParseError) as exc:
        raise ValueError("Cannot read the target PPTX page size") from exc


def cli_page(scene, args):
    cfg = dict(scene.get("pptx", {}))
    target=getattr(args,"pptx_like",None)
    preset=getattr(args,"pptx_size",None)
    margin=getattr(args,"pptx_margin",None)
    if target or preset:
        for key in ("preset", "width", "height"):
            cfg.pop(key, None)
        if target:
            cfg["width"], cfg["height"] = page_size(target)
        else:
            cfg["preset"] = preset
    if margin is not None:
        cfg["margin_mm"] = margin
    if cfg:
        scene["pptx"] = cfg
    return transform(scene)


def transform(scene):
    w, h = scene["width"], scene["height"]
    cfg = scene.get("pptx", {})
    if set(cfg) - {"width", "height", "preset", "margin_mm"}:
        raise ValueError("PPTX settings: use preset or width/height, with optional margin_mm")
    if "width" in cfg or "height" in cfg:
        if "preset" in cfg or not all(k in cfg for k in ("width", "height")):
            raise ValueError("Specify both width and height, without preset")
        nx, ny = cfg["width"], cfg["height"]
    else:
        preset = cfg.get("preset", "source")
        if preset not in {"source", *SIZES}:
            raise ValueError("Unknown PPTX preset")
        nx, ny = SIZES.get(preset, (w, h))
    margin = cfg.get("margin_mm", 0)
    if not all(type(a) in (int, float) and math.isfinite(a) for a in (w,h,nx,ny,margin)):
        raise ValueError("Page size and margins must be finite numbers")
    pad = margin * 96 / 25.4
    if min(w,h) <= 0 or not 96 <= min(nx,ny) <= max(nx,ny) <= 5376 or not 0 <= pad < min(nx,ny)/2:
        raise ValueError("Invalid PPTX page size or margin")
    k = min((nx-2*pad)/w, (ny-2*pad)/h)
    return nx, ny, k, (nx-w*k)/2, (ny-h*k)/2


def project(scene):
    """Scale all absolute drawing dimensions once. Dash patterns use stroke multiples."""
    width, height, k, ox, oy = transform(scene)
    if (k,ox,oy)==(1,0,0):
        return scene
    out = dict(scene, width=width, height=height, nodes=[], edges=[])
    out.pop("pptx", None)
    def pt(x,y):
        return ox+x*k, oy+y*k
    for n in scene["nodes"]:
        m = dict(n)
        m["x"],m["y"] = pt(n["x"],n["y"])
        m["w"],m["h"] = n["w"]*k,n["h"]*k
        m["lw"] = n.get("lw",1.5)*k
        if n.get("text"):
            m["size"] = n.get("size",22)*k
            if m["size"]*.75 < 1:
                raise ValueError(f'{n["id"]}: scaled font < 1 pt. Use a larger page or fewer panels.')
        if n["kind"]=="formula":
            m["size"] = n.get("size",20)*k
        if n["kind"]=="round":
            m["radius"] = n.get("radius",12)*k
        if "parts" in n:
            m["parts"] = [[pt(*v)for v in part]for part in n["parts"]]
        out["nodes"].append(m)
    for e in scene["edges"]:
        edge = dict(e, lw=e.get("lw",2)*k)
        for key in ("via","points"):
            if key in e:
                edge[key] = [pt(*v)for v in e[key]]
        out["edges"].append(edge)
    return out


def audit_page(scene, actual_size, xml):
    """Ensure that grouped outlines, custom paths, connectors and type all survive fitting."""
    w,h,k,_,_ = transform(scene)
    if any(abs(a-round(b*EMU))>1 for a,b in zip(actual_size,(w,h))):
        raise ValueError("Wrong exported page size")
    if not scene.get("pptx"):
        return
    objects = {}
    for obj in xml.iter():
        tag = obj.tag.split("}")[-1]
        if tag in ("sp","cxnSp","grpSp"):
            key = obj.find("./*/{*}cNvPr")
            if key is not None:
                objects[key.get("name")] = obj
    for n in scene["nodes"] + scene["edges"]:
        name = n["id"]
        e = "source" in n
        if e and len(n.get("points",[]))>2:
            names = [name+"."+str(j+1) for j in range(len(n["points"])-1)]
        else:
            names = [name]
        for key in names:
            obj = objects.get(key)
            if obj is None:
                continue
            if e or (n.get("stroke","none")!="none" and n.get("lw",1.5)>0):
                line = obj.find("./{*}spPr/{*}ln")
                if line is None or abs(int(line.get("w",0))-round(n.get("lw",2 if e else 1.5)*k*EMU))>1:
                    raise ValueError("Line width not scaled: "+key)
            if n.get("text"):
                rpr = obj.find(".//{*}rPr")
                if rpr is None or abs(int(rpr.get("sz",0))-round(n.get("size",22)*k*75))>1:
                    raise ValueError("Font size not scaled: "+key)
