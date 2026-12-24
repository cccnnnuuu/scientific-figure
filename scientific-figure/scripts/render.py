"""One local JSON diagram -> editable PowerPoint, draw.io, SVG, PDF and a PNG preview."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from PIL import Image
import ppt_export, mx_export, vector_export
from text_preflight import normalize, preflight

THEMES=Path(__file__).resolve().parent.parent/"assets"/"themes.json"
EXTS=["pptx","drawio","svg","pdf","png"]

def check(ok,msg):
    if not ok:
        raise ValueError(msg)

def port(n,k):
    x,y,w,h=[n[i] for i in ("x","y","w","h")]
    return {"T":[x+w/2,y],"B":[x+w/2,y+h],"L":[x,y+h/2],"R":[x+w,y+h/2]}[k]

def read(path,theme=None):
    d=json.loads(path.read_text(encoding="utf-8-sig"))
    w,h=d["width"],d["height"]
    check(all(96<=v<=5376 for v in (w,h)), "PowerPoint page must be 96 to 5376 pixels per side")
    if any("chart" in n or n["kind"]=="chart" for n in d["nodes"]):
        from chart_vector import expand
        expand(d)
    chosen=theme or d.get("theme","lake")
    palette=json.loads(THEMES.read_text(encoding="utf-8"))[chosen]
    palette.update(d.get("palette",{}))
    objects={}
    for n in d["nodes"]+d["edges"]:
        key=n["id"]
        check(re.fullmatch(r"[A-Za-z_][A-Za-z_0-9.-]*",key) and key not in objects,
              "ID must be unique and start with a letter or underscore: "+key)
        objects[key]=n
        dash=n.get("dash",False)
        if isinstance(dash,list):
            check(len(dash)==2 and all(type(z) in (int,float) and 0<z<=1000 for z in dash),
                  "Specify dash and space as positive stroke multiples: "+key)
        for k in ("color","fill","stroke"):
            if k not in n: continue
            v=n[k]
            if v.startswith("@"): n[k]=v=palette[v[1:]]
            check(v=="none" or re.fullmatch(r"#[a-fA-F0-9]{6}",v),"Invalid color on "+key)
    for n in d["nodes"]:
        if n.get("text"):
            n["text"]=normalize(n["text"])
        x,y,b,c=(n[k] for k in ("x","y","w","h"))
        check(b>0 and c>0 and x>=0 and y>=0 and x+b<=w+.01 and y+c<=h+.01,
              "Node outside canvas: "+n["id"])
        if n["kind"]=="image":
            loc=(path.parent / n["path"]).resolve()
            check(loc.is_relative_to(path.parent.resolve()),"Keep local images beside the source JSON")
            with Image.open(loc) as im:
                check(im.format in ("PNG","JPEG"),"Supply PNG or JPEG for the replaceable inset.")
                if abs((b/c)/(im.width/im.height)-1)>.02: print("Review image aspect ratio:",n["id"])
                im.verify()
            n["path"]=str(loc)
    assigned=set()
    for n in d["nodes"]:
        if not n.get("members"): continue
        children=[objects[k] for k in n["members"]]
        check(not n.get("text") and n["kind"]=="rect" and
              all(n.get(k,"none")=="none" for k in ("fill","stroke")),"Group must be a transparent rect")
        for child in children:
            check(not child.get("members") and child["id"] not in assigned,"Only one group per child")
            assigned.add(child["id"])
        for pos,span in (("x","w"),("y","h")):
            check(abs(min(c[pos] for c in children)-n[pos])<.01 and
                  abs(max(c[pos]+c[span] for c in children)-n[pos]-n[span])<.01,
                  "Group must match child bounds: "+n["id"])
    for e in d["edges"]:
        a,b=objects[e["source"]],objects[e["target"]]
        check(a["id"] not in assigned and b["id"] not in assigned, "Attach edges to groups, not members")
        points=[port(a,e["exit"]),*e.get("via",[]),port(b,e["entry"])]
        for x,y in points: check(0<=x<=w and 0<=y<=h,"Invalid waypoint: "+e["id"])
        for p,q in zip(points,points[1:]):
            check(math.dist(p,q)>.02,"Zero length connector: "+e["id"])
            if abs(p[0]-q[0])>.02 and abs(p[1]-q[1])>.02 and not e.get("diagonal"):
                raise ValueError("Align ports or add explicit waypoints: "+e["id"])
        e["points"]=points
    return d

def architecture_check(d,folder,width_mm=None,min_pt=None):
    """Keep visual findings separate from journal checks and ordinary flowcharts."""
    if not d.get('architecture'):
        return None
    from visual_audit import analyze, write_report
    result=analyze(d,width_mm=width_mm,min_pt=min_pt)
    write_report(result,folder)
    if result['status']=='fail':
        raise ValueError('Inconsistent model connections. See '+str(folder/'visual_audit.md'))
    if result['status']=='review':
        print('Visual review:',folder/'visual_audit.md')
    return result['status']


def verify(d,stem,*,deck=None,slide=1):
    with ZipFile(deck or stem.with_suffix(".pptx")) as z:
        check(z.testzip() is None,"Corrupt presentation")
        s=ET.fromstring(z.read(f"ppt/slides/slide{slide}.xml"))
        ids={k.get("name"):k.get("id") for k in s.iter() if k.tag.endswith("}cNvPr")}
        check(len(ids)==len(set(ids.values())),"Duplicate shape ID")
        from ppt_fit import audit_page
        size=ET.fromstring(z.read("ppt/presentation.xml")).find("{*}sldSz")
        audit_page(d,[int(size.get(k)) for k in ("cx","cy")],s)
        hidden={m for n in d["nodes"] if "chart" in n for m in n["members"]}
        for node in d["nodes"]:
            key=node["id"]
            check((key in ids)==(key not in hidden),"Missing or duplicated PPT shape: "+key)
        if any("chart" in n for n in d["nodes"]):
            from chart_audit import audit_charts
            audit_charts(z,d,s,slide)
        con={c.find(".//{*}cNvPr").get("name"):c for c in s.findall(".//{*}cxnSp")}
        check(len(con)==sum(len(e["points"])-1 for e in d["edges"]),"Connector count")
        for e in d["edges"]:
            count=len(e["points"])-1
            first=con[e["id"]+(".1" if count>1 else "")]
            last=con[e["id"]+(f".{count}" if count>1 else "")]
            check(first.find(".//{*}stCxn").get("id")==ids[e["source"]],"Missing start anchor")
            check(last.find(".//{*}endCxn").get("id")==ids[e["target"]],"Missing end anchor")
    mx=ET.parse(stem.with_suffix(".drawio"))
    cells={c.get("id"):c for c in mx.iter("mxCell")}
    for n in d["nodes"]:
        check(cells[n["id"]].get("value")==n.get("text",""),"Label mismatch: "+n["id"])
    for e in d["edges"]:
        check(all(cells[e["id"]].get(k)==e[k] for k in ("source","target")),"draw.io anchor mismatch")
    svg=ET.parse(stem.with_suffix(".svg"))
    check(len(svg.findall(".//{*}g"))>=len(d["nodes"]),"Missing SVG groups")
    with Image.open(stem.with_suffix(".png")) as img:
        img.verify()

def preview(d,stem,probe=None):
    prog=shutil.which("pdftoppm")
    if prog:
        subprocess.run([prog,"-singlefile","-png","-scale-to-x",str(round(d["width"]*2)),
                        "-scale-to-y",str(round(d["height"]*2)),str(stem.with_suffix(".pdf")),str(stem)],check=True)
    elif probe:
        subprocess.run([probe,"-B","-X","utf8","-c",
                        "import sys,fitz; d=fitz.open(sys.argv[1]); d[0].get_pixmap(dpi=192).save(sys.argv[2])",
                        str(stem.with_suffix(".pdf")),str(stem.with_suffix(".png"))],check=True)
    else:
        try: import pymupdf
        except ImportError:
            try: import fitz as pymupdf
            except ImportError as e: raise RuntimeError("Add pdftoppm to PATH or install PyMuPDF for PNG previews") from e
        with pymupdf.open(stem.with_suffix(".pdf")) as doc:
            doc[0].get_pixmap(dpi=192).save(str(stem.with_suffix(".png")))

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",type=Path)
    ap.add_argument("--out",type=Path,help="Output directory (required unless --check-only)")
    ap.add_argument("--check-only",action="store_true",help="Check layout, fonts and text without writing files")
    ap.add_argument("--strict",action="store_true",help="Stop before export on text overflow")
    ap.add_argument("--theme",choices=list(json.loads(THEMES.read_text(encoding="utf-8"))))
    ap.add_argument("--force",action="store_true",help="Replace only previously generated flow.* exports")
    import ppt_fit
    ppt_fit.add_args(ap)
    a=ap.parse_args()
    if not a.out and not a.check_only:
        ap.error("Specify an output directory with --out")
    d=read(a.input.resolve(),a.theme)
    try:
        ppt_fit.cli_page(d,a)
        ppt_fit.project(d)
        warnings=preflight(d,strict=a.strict)
    except ValueError as exc:
        ap.error(str(exc))
    if a.check_only:
        print("Text preflight:", "review required" if warnings else "passed")
        return
    a.out.mkdir(exist_ok=True,parents=True)
    if not a.force and any((a.out/("flow."+x)).exists() for x in EXTS):
        ap.error("Use a new output folder to preserve existing edits, or specify --force")
    architecture_check(d,a.out)
    with tempfile.TemporaryDirectory(dir=a.out) as t:
        stem=Path(t)/"flow"
        ppt_export.export(d,stem.with_suffix(".pptx"))
        mx_export.export(d,stem.with_suffix(".drawio"))
        vector_export.export(d,stem.with_suffix(".svg"),stem.with_suffix(".pdf"))
        preview(d,stem)
        verify(d,stem)
        # New files inherit the destination folder's normal permissions on Windows.
        for ext in EXTS:
            shutil.copyfile(stem.with_suffix("."+ext), a.out/("flow."+ext))
    print(d["name"],len(d["nodes"]),"objects,",len(d["edges"]),"connections ->",a.out.resolve())
    if warnings:
        print("Text preflight: review required")

if __name__=="__main__": main()
