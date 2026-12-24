"""Small native-shape canvas for scientific-figure's existing render.py."""
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
import json
import math
import os
import re
from PIL import ImageFont
if "." in (__package__ or ""):
    from ..vector_export import _font_source
    from ..font_probe import check_sfnt
else:
    from vector_export import _font_source
    from font_probe import check_sfnt

INK = "#172E46"
WIRE = "#324F66"
WHITE = "#FFFFFF"
BLUE = "#236DB0"
TEAL = "#088477"
ORANGE = "#CB651D"
VIOLET = "#7453A7"


def mix(color, target=WHITE, fraction=.5):
    if not 0 <= fraction <= 1:
        raise ValueError("fraction must be in [0,1]")
    def rgb(s):
        if not re.fullmatch("#[0-9a-fA-F]{6}", s):
            raise ValueError("expected #RRGGBB")
        return [int(s[i:i+2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(u*(1-fraction)+v*fraction)
                                    for u,v in zip(rgb(color), rgb(target)))


def dark(c, amount=.32):
    return mix(c, "#101E34", amount)


@lru_cache(maxsize=24)
def _load_face(path, index):
    check_sfnt(path, index)
    return ImageFont.truetype(path, 100, index=index)


def _face(name, bold):
    try:
        source = _font_source(name, bold)
    except FileNotFoundError:
        if os.environ.get("FLOW_FONT") or (bold and os.environ.get("FLOW_FONT_BOLD")):
            raise
        return None
    return _load_face(*source)


class Canvas:
    """One independent diagram. Rectangles use left/top, labels use anchor/middle."""
    def __init__(self, width, height, name="Architecture"):
        self.nodes, self.edges, self.items = [], [], {}
        self.spec = dict(name=name, width=width, height=height, font="Arial",
                         theme="lake", nodes=self.nodes, edges=self.edges,
                         components={}, text_fit=[])
        self._group = None
        self._serial = 0

    def _id(self, key=None):
        if key is None:
            self._serial += 1
            key = f"_{self._serial}"
        if key in self.items or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9.-]*",key):
            raise ValueError(f"invalid or duplicate id {key}")
        return key

    def shape(self, kind, x, y, w, h, fill="none", stroke="none", lw=1., key=None, **kw):
        key = self._id(key)
        if (not all(map(math.isfinite,(x,y,w,h,lw))) or min(w,h)<=0 or lw<0 or
                x<0 or y<0 or x+w>self.spec["width"]+.01 or y+h>self.spec["height"]+.01):
            raise ValueError(f"{key} outside canvas or invalid dimensions: {x,y,w,h} {kw.get('text','')}")
        node = dict(id=key, kind=kind, x=x,y=y,w=w,h=h, fill=fill,stroke=stroke,lw=lw,**kw)
        self.nodes.append(node)
        self.items[key] = node
        return key

    def rect(self,x,y,w,h,fill="none",stroke="none",lw=1.,radius=0,**kw):
        return self.shape("round" if radius else "rect",x,y,w,h,fill,stroke,lw,radius=radius,**kw)

    def dot(self,x,y,r,fill=WHITE,stroke=INK,lw=1.6,**kw):
        return self.shape("ellipse",x-r,y-r,r*2,r*2,fill,stroke,lw,**kw)

    def paths(self,parts,fill="none",stroke="none",lw=1.,closed=True,**kw):
        if not parts:
            return
        xx, yy = zip(*(p for part in parts for p in part))
        m = .12+lw/2
        return self.shape("path",min(xx)-m,min(yy)-m,max(xx)-min(xx)+2*m,
                          max(yy)-min(yy)+2*m,fill,stroke,lw,parts=parts,closed=closed,**kw)

    def line(self,points,color=WIRE,lw=1.8,**kw):
        return self.paths([points],"none",color,lw,False,**kw)

    def text(self,x,y,text,size=24,color=INK,bold=False,width=None,align="center",
             serif=False,key=None):
        text = str(text)
        family = ("Microsoft YaHei" if re.search(r"[\u3400-\u9fff]",text)
                  else "Times New Roman" if serif else "Arial")
        face = _face(family, bold)
        def measure(s):
            if face:
                return face.getlength(s)/100
            return sum(1 if ord(ch)>255 else .62 for ch in s)
        em = max(map(measure,text.split("\n")))
        if width is None:
            width = size*em*1.04+6
        fs = round(min(size,(width-2)/(em+.001)),2)
        if fs<=0 or not text.strip():
            raise ValueError("empty label or no space")
        if fs < .95*size:
            self.spec["text_fit"].append([text,size,fs])
        h = fs*1.32*(1+text.count("\n"))
        x -= width*{"left":0,"center":.5,"right":1}[align]
        return self.shape("text",x,y-h/2,width,h,text=text,font=family,size=fs,
                          color=color,bold=bold,align=align,key=key)

    @contextmanager
    def group(self,key,kind="custom",**meta):
        """Keep the native one-level group constraint of PPTX and draw.io."""
        if self._group:
            raise ValueError("nested groups unsupported; use sibling components")
        self._group = self._id(key)
        start = len(self.nodes)
        try:
            yield self
            children = self.nodes[start:]
            if not children:
                raise ValueError("empty group")
            x,y = (min(n[k] for n in children) for k in ("x","y"))
            r,b = (max(n[k]+n[d] for n in children) for k,d in (("x","w"),("y","h")))
            self.rect(x,y,r-x,b-y,key=key,members=[n["id"] for n in children])
            self.spec["components"][key] = dict(kind=kind, **meta)
        except Exception:
            for n in self.nodes[start:]:
                self.items.pop(n["id"],None)
            del self.nodes[start:]
            raise
        finally:
            self._group = None

    def port(self,key,side):
        n = self.items[key]
        x,y,w,h = [n[k] for k in ("x","y","w","h")]
        return {"L":(x,y+h/2),"R":(x+w,y+h/2),"T":(x+w/2,y),"B":(x+w/2,y+h)}[side]

    def link(self,a,b,color=WIRE,lw=3.,via=(),start="R",end="L",arrow=True,dash=False,key=None):
        """Use component IDs for native attachments, or a pair of free (x,y) coordinates."""
        if self._group:
            raise ValueError("connect after closing both groups")
        def pin(p):
            if isinstance(p,str):
                if p not in self.items or "kind" not in self.items[p]:
                    raise ValueError("unknown endpoint "+p)
                return p
            return self.rect(p[0]-.1,p[1]-.1,.2,.2)
        a,b = pin(a),pin(b)
        key = self._id(key)
        edge = dict(id=key,source=a,target=b,exit=start,entry=end,via=list(via),
                    color=color,lw=lw,arrow=arrow,dash=dash,diagonal=True)
        self.edges.append(edge)
        self.items[key] = edge
        return key

    def save(self,path):
        path = Path(path)
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(self.spec,ensure_ascii=False,allow_nan=False,
                                   separators=(",",":")),encoding="utf8")
        return path
