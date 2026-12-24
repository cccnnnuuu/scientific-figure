"""Create a slide with real PowerPoint connectors, editable text and replaceable pictures."""
from pptx import Presentation
from paths import ppt_path
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE as Shape, MSO_CONNECTOR as Conn
from pptx.enum.text import MSO_AUTO_SIZE, MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt
from lxml import etree as ET

def rgb(s):
    return RGBColor.from_string(s.lstrip("#").upper())

def px(n):
    return Emu(round(n*9525))

def clean(s):
    # DrawingML defaults from the template may otherwise add shadows or accent colors.
    el=s._element
    style=el.find(qn('p:style'))
    if style is not None:
        el.remove(style)
    s.shadow.inherit=False

def outline(s,n,color,width):
    if color=="none" or width==0:
        s.line.fill.background()
        return
    s.line.color.rgb=rgb(color)
    s.line.width=px(width)
    ln=s.line._get_or_add_ln()
    ln.set("cap","flat")
    if n.get("dash"):
        for t in list(ln):
            if ET.QName(t).localname in ("prstDash","custDash"): ln.remove(t)
        da=ET.SubElement(ln,qn("a:custDash"))
        length,gap=n["dash"] if isinstance(n["dash"],list) else (4,3)
        ET.SubElement(da,qn("a:ds"),d=str(round(length*1e5)),sp=str(round(gap*1e5)))
    ET.SubElement(ln,qn("a:round"))

def put_text(s,n,default):
    t=s.text_frame
    t.clear()
    t.auto_size=MSO_AUTO_SIZE.NONE
    t.margin_left=t.margin_right=t.margin_bottom=t.margin_top=0
    t.vertical_anchor=MSO_ANCHOR.MIDDLE
    t.word_wrap=False
    sz=n.get("size",22)
    for i,line in enumerate(n["text"].split("\n")):
        p=t.add_paragraph() if i else t.paragraphs[0]
        p.alignment={"left":PP_ALIGN.LEFT,"center":PP_ALIGN.CENTER,"right":PP_ALIGN.RIGHT}[n.get("align","center")]
        p.space_after=p.space_before=Pt(0)
        if "\n" in n["text"]:
            p.line_spacing=Pt(sz*.9)
        r=p.add_run()
        r.text=line
        name=n.get("font",default)
        r.font.name=name
        r.font.size=Pt(sz*.75)
        r.font.bold=bool(n.get("bold"))
        if n.get("italic"):
            r.font.italic=True
        r.font.color.rgb=rgb(n.get("color","#17324D"))
        pr=r._r.get_or_add_rPr()
        pr.set('lang','zh-CN')
        ET.SubElement(pr,qn("a:ea"),typeface=name)

def export(spec,path,*,variants=()):
    """Keep the master and any distinct journal layouts in one editable deck."""
    prs=Presentation()
    from ppt_fit import transform
    w,h,*_ = transform(spec)
    prs.slide_width,prs.slide_height=px(w),px(h)
    prs.core_properties.title=spec["name"]
    prs.core_properties.author=""
    _add_slide(prs,spec,spec["name"])
    for title,layout in variants:
        if (layout['width'],layout['height'])!=(spec['width'],spec['height']):
            raise ValueError('All slides must use the master canvas size')
        if transform(layout)[:2] != (w,h):
            raise ValueError("All variants must use the same PPTX page size")
        _add_slide(prs,layout,title)
    prs.save(str(path))


def _add_slide(prs,spec,title):
    from ppt_fit import project, transform
    _,_,scale,ox,oy=transform(spec)
    spec=project(spec)
    # A native chart occupies its vector group's place in the z-order.
    # Never leave a second, stale set of axes or marks behind the chart.
    hidden={m for n in spec["nodes"] if "chart" in n for m in n.get("members",())}
    sl=prs.slides.add_slide(prs.slide_layouts[6])
    sl.background.fill.solid()
    sl.background.fill.fore_color.rgb=rgb("#FFFFFF")
    sl._element.cSld.set("name",title)
    obj={}
    kinds={"rect":Shape.RECTANGLE,"round":Shape.ROUNDED_RECTANGLE,
           "ellipse":Shape.OVAL,"diamond":Shape.DIAMOND}
    for n in spec["nodes"]:
        if n["id"] in hidden: continue
        kind=n["kind"]
        geom=[px(n[k]) for k in ("x","y","w","h")]
        if "chart" in n:
            from ppt_charts import add_chart
            c=n["chart"]
            if "box" in c:
                x,y,w,h=c["box"]
                geom=list(map(px,(ox+scale*x,oy+scale*y,scale*w,scale*h)))
            s=add_chart(sl,c,geom,scale,spec.get("font","Microsoft YaHei"))
        elif kind=="path":
            s=ppt_path(sl,n)
        elif kind=="image":
            s=sl.shapes.add_picture(str(n["path"]),*geom)
        else:
            s=(sl.shapes.add_textbox(*geom) if kind=="text" else
               sl.shapes.add_shape(kinds[kind],*geom))
            clean(s)
            if kind=="round":
                s.adjustments[0]=min(.5,n.get("radius",12)/min(n["h"],n["w"]))
            fill=n.get("fill","none")
            if fill=="none": s.fill.background()
            else:
                s.fill.solid()
                s.fill.fore_color.rgb=rgb(fill)
            outline(s,n,n.get("stroke","none"),n.get("lw",1.5))
            if n.get("text"):
                put_text(s,n,spec.get("font","Microsoft YaHei"))
        s.name=n["id"]
        if kind=="text" and n.get("rotation"):
            s.rotation=float(n["rotation"])
        obj[s.name]=s
    for n in spec["nodes"]:
        if not n.get("members") or "chart" in n: continue
        shell=obj[n["id"]]
        items=[obj[m] for m in n["members"]]
        group=sl.shapes.add_group_shape(items)
        group.name=n["id"]
        # Preserve the planned z-order when converting a placeholder to a native group.
        shell._element.addnext(group._element)
        shell._element.getparent().remove(shell._element)
        obj[n["id"]]=group
    ports={"T":0,"L":1,"B":2,"R":3}
    def port_id(name,side):
        node=next(k for k in spec["nodes"] if k["id"]==name)
        return ports[side]*(2 if node["kind"]=="ellipse" else 1)
    for edge in spec["edges"]:
        pts=edge["points"]
        for i,(a,b) in enumerate(zip(pts,pts[1:])):
            s=sl.shapes.add_connector(Conn.STRAIGHT,*map(px,(*a,*b)))
            clean(s)
            s.name=edge["id"]+("."+str(i+1) if len(pts)>2 else "")
            outline(s,edge,edge.get("color","#17324D"),edge.get("lw",2))
            # Set attachment metadata directly to preserve the already calculated route.
            cp=s._element.nvCxnSpPr.cNvCxnSpPr
            if i==0:
                st=cp.get_or_add_stCxn()
                st.id=obj[edge["source"]].shape_id
                st.idx=port_id(edge["source"],edge["exit"])
            if i==len(pts)-2:
                end=cp.get_or_add_endCxn()
                end.id=obj[edge["target"]].shape_id
                end.idx=port_id(edge["target"],edge["entry"])
                if edge.get("arrow",True):
                    ET.SubElement(s.line._get_or_add_ln(),qn("a:tailEnd"),
                                  type="triangle",w="med",len="lg")
