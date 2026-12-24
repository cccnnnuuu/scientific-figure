"""Check the generated native chart parts, caches, source ranges and workbooks."""
from io import BytesIO
from math import isclose
from posixpath import dirname, basename, join, normpath
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from chart_model import heading, serial
from ppt_fit import transform

RID="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _target(deck,part,ref,role):
    rels=ET.fromstring(deck.read(join(dirname(part),"_rels",basename(part)+".rels")))
    rel=next((e for e in rels if e.get("Id")==ref.get(RID)),None)
    if rel is None or rel.get("TargetMode")=="External" or not rel.get("Type","").endswith("/"+role):
        raise ValueError("Chart must have internal "+role+" relationship: "+part)
    return normpath(join(dirname(part),rel.get("Target"))).lstrip("/")


def _check_series(s,field,values,ref):
    src=s.find("{*}"+field)
    if src is None or src.findtext("*/{*}f")!=ref:
        raise ValueError("Unexpected chart range: "+ref)
    cache=src.find("*/{*}numCache")
    if cache is None:cache=src.find("*/{*}strCache")
    if cache is None or int(cache.find("{*}ptCount").get("val"))!=len(values):
        raise ValueError("Missing or incomplete data cache: "+ref)
    present={int(pt.get("idx")):pt.findtext("{*}v") for pt in cache.findall("{*}pt")}
    if len(present)!=sum(v is not None for v in values):
        raise ValueError("Unexpected chart blanks: "+ref)
    for i,v in enumerate(values):
        if v is None:continue
        actual=present.get(i)
        if actual is None or not (actual==v if isinstance(v,str) else isclose(float(actual),v,abs_tol=1e-12)):
            raise ValueError(f"Chart differs from source: {ref} at index {i}")


def _check_data(book,chart):
    from xlsxwriter.utility import xl_col_to_name
    if book.testzip() or any(name.startswith("xl/externalLinks/") for name in book.namelist()):
        raise ValueError("Expected a self-contained Excel workbook")
    data=ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
    strings=[x.findtext("{*}t") for x in ET.fromstring(book.read("xl/sharedStrings.xml"))]
    cells={cell.get("r"):cell for cell in data.iterfind(".//{*}c")}
    def check_cell(key,want):
        cell=cells.get(key)
        v=None if cell is None else cell.findtext("{*}v")
        if want is None:
            ok=v is None
        elif isinstance(want,str):
            ok=v is not None and cell.get("t")=="s" and strings[int(v)]==want
        else:
            ok=v is not None and cell.find("{*}f") is None and isclose(float(v),want,abs_tol=1e-12)
        if not ok:raise ValueError("Embedded workbook mismatch: Data!"+key)
    def linked(key,expr):
        if key not in cells or expr not in (cells[key].findtext("{*}f") or ""):
            raise ValueError("Missing calculation in Data!"+key)
    mode=chart.get("summary")
    if mode:
        linked("F2","F4")
        if cells["F2"].findtext("{*}v")!=heading(chart):
            raise ValueError("Summary is not linked to the data")
        if mode=="slope":
            linked("F4","SLOPE(")
        elif mode=="highlight":
            row=str(chart["series"][0]["highlight"]+2)
            linked("F4","B"+row)
            linked("C"+row,"B"+row)
        elif mode=="metrics":
            for key,expr in [("F4","COUNT("),("F5","DEVSQ("),("F6","SUMPRODUCT("),("F7","SQRT(")]:
                linked(key,expr)
    xy=chart["type"]=="scatter"
    for i,s in enumerate(chart["series"]):
        xcol,ycol=(i*2,i*2+1) if xy else (0,i+1)
        labels=s["x_values"] if xy else chart["categories"]
        check_cell(xl_col_to_name(ycol)+"1",s["name"])
        for j,(x,y) in enumerate(zip(labels,s["values"]),2):
            if chart.get("date_axis"):x=serial(x)
            if chart.get("summary")=="slope":x=int(x)
            check_cell(xl_col_to_name(xcol)+str(j),x)
            check_cell(xl_col_to_name(ycol)+str(j),y)


def audit_charts(deck,scene,slide,index=1):
    from chart_book import ref
    from chart_model import density_counts,DEFAULT_DENSITY
    from math import ceil
    native={n["id"]:n for n in scene["nodes"] if "chart" in n}
    frames={f.find("{*}nvGraphicFramePr/{*}cNvPr").get("name"):f
            for f in slide.findall(".//{*}graphicFrame") if f.find(".//{*}chart") is not None}
    if len(frames)!=len(slide.findall(".//{*}graphicFrame//{*}chart")) or set(native)!=set(frames):
        raise ValueError("Expected one native chart per chart region")
    _,_,k,ox,oy=transform(scene)
    linked=set()
    for key,n in native.items():
        c=n["chart"]
        frame=frames[key]
        geom=frame.find("{*}xfrm")
        x,y,w,h=c.get("box",[n[a] for a in ("x","y","w","h")])
        attrs=[geom.find("{*}"+tag).get(a) for tag,a in
               (("off","x"),("off","y"),("ext","cx"),("ext","cy"))]
        if any(abs(int(a)-round(b*9525))>1 for a,b in zip(attrs,(ox+x*k,oy+y*k,w*k,h*k))):
            raise ValueError("Chart fit mismatch: "+key)
        path=_target(deck,f"ppt/slides/slide{index}.xml",frame.find(".//{*}chart"),"chart")
        root=ET.fromstring(deck.read(path))
        embedded=_target(deck,path,root.find("{*}externalData"),"package")
        if embedded in linked:raise ValueError("Charts should have independent embedded worksheets")
        linked.add(embedded)
        with ZipFile(BytesIO(deck.read(embedded))) as wb:
            _check_data(wb,c)
        is_marked=c.get("summary")=="highlight"
        if c.get("summary"):
            title_ser=root.findall(".//{*}ser")[int(is_marked)]
            _check_series(title_ser,"tx",[heading(c)],"Data!$F$2")
            if root.find(".//{*}legend") is None:raise ValueError("Missing summary legend")
        kind=c["type"]
        block=root.find(".//{*}"+{"scatter":"scatterChart","line":"lineChart","column":"barChart"}[kind])
        if block is None:
            raise ValueError("Unexpected chart type: "+key)
        def line_width(obj,width,name):
            ln=obj.find("{*}spPr/{*}ln") if obj is not None else None
            if ln is None or abs(int(ln.get("w",0))-round(k*width*9525))>1:
                raise ValueError(name+" width mismatch: "+key)
        for role in ("valAx","dateAx","catAx"):
            for axis in root.findall(".//{*}"+role):
                line_width(axis,c.get("axis_lw",1.55),"Axis")
                grid=axis.find("{*}majorGridlines")
                if grid is not None:
                    line_width(grid,c.get("grid_lw",1),"Grid")
        actual=block.findall("{*}ser")
        xy=kind=="scatter"
        den=c.get("density")
        count=len(c["series"])
        if den:
            count=len(den.get("colors",DEFAULT_DENSITY))
            bands=[min(count,ceil(n/den["step"]))for n in density_counts(c)]
        if len(actual)!=count+int(bool(c.get("identity")))+int(is_marked):
            raise ValueError("Wrong native series count: "+key)
        for i,ser in enumerate(actual):
            if i==count and is_marked:
                s=c["series"][0]
                vals=[y if j==s["highlight"]else None for j,y in enumerate(s["values"])]
                _check_series(ser,"val",vals,ref("Data",2,len(vals)))
                continue
            if i==count:
                line_width(ser,c.get("identity_lw",1.25),"Reference line")
                ends=[c["x_axis"][name]for name in ("min","max")]
                for field in ("xVal","yVal"):_check_series(ser,field,ends,ref("Calc",28,2))
                continue
            item=c["series"][0 if den else i]
            if bool(item.get("trendline"))!=(ser.find("{*}trendline") is not None):
                raise ValueError("Native trend mismatch: "+key)
            if kind=="line" or item.get("connect"):
                line_width(ser,item.get("lw",2.5),"Line")
            if item.get("trendline"):
                line_width(ser.find("{*}trendline"),item.get("trend_lw",2.5),"Trend")
            xs=item["x_values"] if xy else c["categories"]
            if c.get("date_axis"):xs=[serial(x)for x in xs]
            if c.get("summary")=="slope":xs=[int(x)for x in xs]
            ys=item["values"]
            xcol,ycol=(i*2,i*2+1) if xy else (0,i+1)
            if den:
                xcol,ycol=0,i+3
                ys=[y if b==i+1 else None for y,b in zip(ys,bands)]
            _check_series(ser,"xVal" if xy else "cat",xs,ref("Data",xcol,len(xs)))
            _check_series(ser,"yVal" if xy else "val",ys,ref("Calc" if den else "Data",ycol,len(ys)))
