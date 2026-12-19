"""Detect displaced ink and local discrepancies. A low difference is not proof of fidelity."""
import json,base64
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from collections import Counter

from PIL import Image,ImageFilter
import numpy as np

from . import DEFAULT_PPT_MATH
from .measure import bitmap


def encoded(im):
    buf=BytesIO()
    im.save(buf,format='PNG')
    return 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')


def page_metrics(reference,rendered):
    """Coordinate-preserving comparison. No translation or automatic warping."""
    w,h=reference.size
    if abs(rendered.width*h-rendered.height*w) > max(w,h)*1.5:
        raise ValueError('Aspect ratio mismatch. Supply an uncropped page export.')
    actual=rendered.resize((w,h),Image.Resampling.LANCZOS)
    x,y=[np.asarray(im.convert('RGB'),dtype=np.uint8) for im in (reference,actual)]
    diff=np.abs(x.astype('int16')-y).mean(axis=2,dtype=np.float32)
    dark=[im.min(axis=-1)<145 for im in (x,y)]
    # Count foreground on either image that has no nearby counterpart.
    def near(mask):
        return np.array(Image.fromarray(mask.astype('uint8')).filter(ImageFilter.MaxFilter(5)))>0
    missing=dark[0]&~near(dark[1])
    extra=dark[1]&~near(dark[0])
    values=dict(size=[w,h],compared_px=list(rendered.size),rgb_mae=round(float(diff.mean()),4),
                share_over_32=round(float((diff>32).mean()),6),
                missing_dark_px=int(missing.sum()),extra_dark_px=int(extra.sum()),
                dark_pixel_counts=[int(m.sum()) for m in dark],tolerance_px=2)
    group=[]
    pitch=max(24,round(min(w,h)/14))
    for top in range(0,h,pitch):
        for left in range(0,w,pitch):
            right,bottom=min(left+pitch,w),min(top+pitch,h)
            block=diff[top:bottom,left:right]
            group.append((float(block.sum())/pitch**2,dict(box=[left,top,right,bottom],
                          rgb_mae=round(float(block.mean()),2))))
    values['hotspots']=[d for v,d in sorted(group,key=lambda kv:-kv[0])[:10] if v>0]
    heat=255-np.minimum(240,diff*1.5).astype('uint8')
    paint=np.stack([heat,heat,heat],axis=-1)
    paint[missing]=(194,45,39)
    paint[extra]=(20,105,193)
    return values,actual,Image.fromarray(paint)


def compare(reference,preview,folder):
    ref=bitmap(reference)
    report,actual,heat=page_metrics(ref,bitmap(preview))
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    heat.save(folder/'difference.png')
    (folder/'comparison.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    data=VIEWER.replace('__REFERENCE__',encoded(ref)).replace('__PREVIEW__',encoded(actual))
    data=data.replace('__DIFF__',encoded(heat)).replace('__MAE__',str(report['rgb_mae']))
    data=data.replace('__PERCENT__',f"{100*report['share_over_32']:.2f}")
    (folder/'compare.html').write_text(data,encoding='utf8')
    return report


def check_equations(slide,spec,formula_ids,ppt_math):
    """Audit all XML branches, including content not shown by PowerPoint."""
    if ppt_math not in ('office','group'):
        raise ValueError('Unknown PowerPoint math mode')
    inventory=slide.findall('.//{*}cNvPr')
    numbers=[p.get('id') for p in inventory]
    names=Counter(p.get('name') for p in inventory)
    if len(numbers)!=len(set(numbers)):
        raise ValueError('Duplicate PowerPoint shape ID. Check for overlapping equation copies.')
    objects={n['id']:n for n in spec['nodes']}
    native=ppt_math=='office'
    if len(slide.findall('.//{*}oMath'))!=(len(formula_ids) if native else 0):
        raise ValueError('Native formula count mismatch')
    owners={}
    for tag,nv in [('sp','nvSpPr'),('grpSp','nvGrpSpPr')]:
        for obj in slide.findall('.//{*}'+tag):
            prop=obj.find('./{*}'+nv+'/{*}cNvPr')
            if prop is not None:
                owners[prop.get('name')]=(tag,obj)
    for key in formula_ids:
        if names[key]!=1 or key not in owners:
            raise ValueError('Expected exactly one PowerPoint formula: '+key)
        tag,obj=owners[key]
        members=objects[key]['members']
        if native:
            if (tag!='sp' or len(obj.findall('.//{*}oMath'))!=1 or
                    any(names[part] for part in members)):
                raise ValueError('Office Math has missing or duplicate content: '+key)
        else:
            children={p.get('name') for p in obj.findall('./{*}sp/{*}nvSpPr/{*}cNvPr')}
            if tag!='grpSp' or children!=set(members) or any(names[part]!=1 for part in members):
                raise ValueError('Invalid grouped equation: '+key)
    for alt in slide.findall('.//{*}AlternateContent'):
        if alt.find('./{*}Choice//{*}oMath') is not None and alt.findall('./{*}Fallback/*'):
            raise ValueError('Visible fallback content behind an equation')


def inspect(stem,spec,formula_ids,ppt_math=DEFAULT_PPT_MATH):
    """Check the delivered package again after selecting its equation format."""
    with ZipFile(stem.with_suffix('.pptx')) as archive:
        if archive.testzip():
            raise ValueError('PPTX CRC failed')
        slide=ET.fromstring(archive.read('ppt/slides/slide1.xml'))
    links=slide.findall('.//{*}cxnSp')
    expected=sum(len(e['points'])-1 for e in spec['edges'])
    if len(links)!=expected:
        raise ValueError('PPTX connector count changed')
    line_widths=[]
    diagonal=0
    for elem in links:
        ext=elem.find('./{*}spPr/{*}xfrm/{*}ext')
        x,y=int(ext.get('cx')),int(ext.get('cy'))
        if x==y==0:
            raise ValueError('Zero-length PowerPoint segment')
        if min(x,y)>1:
            diagonal+=1
        ln=elem.find('./{*}spPr/{*}ln')
        line_widths.append(round(int(ln.get('w'))/12700,4))
    check_equations(slide,spec,formula_ids,ppt_math)
    mx=ET.parse(stem.with_suffix('.drawio'))
    svg=ET.parse(stem.with_suffix('.svg'))
    ids={c.get('id') for c in mx.iter('mxCell')}
    svg_ids={c.get('id') for c in svg.findall('.//{*}g')}
    if set(formula_ids)-(ids&svg_ids):
        raise ValueError('Equation vector fallback missing')
    rasters=[n['id'] for n in spec['nodes'] if n['kind']=='image']
    if len(slide.findall('.//{*}pic'))!=len(rasters) or len(svg.findall('.//{*}image'))!=len(rasters):
        raise ValueError('Image count mismatch')
    return dict(native_math=formula_ids if ppt_math=='office' else [],
                grouped_math=formula_ids if ppt_math=='group' else [],ppt_math=ppt_math,
                rasters=rasters,edges=len(spec['edges']),ppt_segments=expected,
                ppt_diagonals=diagonal,connector_widths_pt=dict(Counter(line_widths)),
                groups=[n['id'] for n in spec['nodes'] if n.get('members') and n['id'] not in formula_ids],
                text_labels=[n['id'] for n in spec['nodes'] if n.get('text') and n['kind']!='image'],
                vector_paths=sum(1 for n in spec['nodes'] if n['kind']=='path'))


VIEWER="""<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>原图与复现稿对照</title>
<style>
*{box-sizing:border-box}body{font:15px/1.6 system-ui,'Microsoft YaHei',sans-serif;color:#193939;margin:0;background:#eef3f3}
main{max-width:1570px;margin:auto;padding:12px 2vw}h1{font-size:23px;letter-spacing:.04em;margin:0}
header,nav{display:flex;gap:10px;align-items:center;flex-wrap:wrap;justify-content:space-between}nav{justify-content:flex-start;padding:10px 0}
button{font:inherit;border-radius:7px;padding:6px 15px;border:1px solid #becfce;color:inherit;background:white;cursor:pointer}
[aria-pressed=true]{color:white;background:#00675f}small{color:#466261}input{accent-color:#00675f;min-width:165px;flex:1}
#frame{position:relative;box-shadow:0 1px 7px #1231;touch-action:pan-y;background:white;overflow:hidden}img{display:block;width:100%}
#paper,#delta,#bar{position:absolute;inset:0}#bar{width:2px;background:#009584;pointer-events:none}
[hidden]{display:none}p{margin:5px 0}#paper{clip-path:inset(0 50% 0 0)}
</style><main><header><h1>原图与复现稿对照</h1><small>RGB 平均绝对差 __MAE__ / 255　通道平均差大于 32 的像素占 __PERCENT__%</small></header>
<nav><button>左右对照</button><button>原图</button><button>复现稿</button><button>差异</button>
<input type="range" aria-label="原图占比" value="50" id="slider" min="0" max="100"></nav>
<p id="note"></p><div id="frame"><img id="art" src="__PREVIEW__" alt="复现稿"><img id="paper" src="__REFERENCE__" alt="原图">
<img id="delta" src="__DIFF__" alt="差异" hidden><div id="bar"></div></div></main>
<script>
const get=id=>document.getElementById(id),bts=[...document.querySelectorAll("button")];
function choose(mode){
 bts.forEach((b,i)=>b.setAttribute("aria-pressed",i===mode));
 const amount=[get("slider").value,100,0,0][mode];
 get("paper").style.clipPath="inset(0 "+(100-amount)+"% 0 0)";
 get("delta").hidden=mode!==3;get("bar").hidden=mode!==0;get("bar").style.left=amount+"%";
 get("note").textContent=["左侧原图，右侧复现稿。拖动滑块或点击图中位置。","输入参考图","本次导出像素预览","红色为原图独有深色，蓝色为复现稿独有深色，容差 2 像素。灰色表示其余差异。"][mode];
}
bts.forEach((b,i)=>b.onclick=()=>choose(i));get("slider").oninput=()=>choose(0);
get("frame").onclick=e=>{let s=e.currentTarget.getBoundingClientRect();get("slider").value=100*(e.clientX-s.left)/s.width;choose(0)};
choose(0);
</script></html>"""
