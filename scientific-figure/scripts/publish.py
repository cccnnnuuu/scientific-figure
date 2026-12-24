"""Publish a flow.json to one or several journal profiles. Keep originals untouched."""
import argparse, copy, hashlib, json, math, os, shutil, subprocess, sys
from pathlib import Path
from profiles import select, save_data, ROOT
from text_preflight import exceeds, label_box, preflight

def audit_python(custom):
    for c in (custom or os.environ.get("SCIFIG_AUDIT_PYTHON"),sys.executable,shutil.which("python")):
        if not c: continue
        cmd=[str(c),'-B','-X','utf8','-c','import fitz, PIL; assert hasattr(fitz,"open")']
        if subprocess.run(cmd,capture_output=True).returncode==0:return str(c)
    raise RuntimeError('Install PyMuPDF and Pillow, or pass --audit-python with a Python that provides both')

def overlap(a,b):
    return min(a[2],b[2])-max(a[0],b[0])>.5 and min(a[3],b[3])-max(a[1],b[1])>.5

def fit(d,width,pt,enabled):
    """A bounded pass. Do not relocate data, shrink scientific text or force a collision."""
    target=math.ceil(pt*25.4*d['width']/width/72*100)/100
    labels={n['id']:n for n in d['nodes'] if n.get('text','').strip()}
    boxes={k:label_box(n,d,n.get('size',22)) for k,n in labels.items()}
    edits=[]; retained=[]
    for k,n in labels.items():
        sz=n.get('size',22)
        if not enabled or sz>=target or n.get('lock_size'):continue
        x,y,x2,y2=b=label_box(n,d,target)
        if (x>=max(0,n['x']-.1) and x2<=min(d['width'],n['x']+n['w']+.1) and
            y>=max(0,n['y']-.1) and y2<=min(d['height'],n['y']+n['h']+.1) and
            not any(overlap(b,q) for kk,q in boxes.items() if kk!=k)):
            n['size']=target
            edits.append([k,sz,target])
            boxes[k]=b
        else:retained.append(k)
    pairs=[]; overflow=[]
    for i,(k,b) in enumerate(boxes.items()):
        n=labels[k]
        if exceeds(n,b[2]-b[0],b[3]-b[1]):overflow.append(k)
        for kk in list(boxes)[:i]:
            if overlap(b,boxes[kk]):pairs.append([k,kk])
    checks=[['文字交叠初筛',not pairs,f'{len(pairs)} 组疑似相交，依据字形宽度与估计行高。','项目目标'],
            ['文本框容量',not overflow,f'{len(overflow)} 处可能溢出。','项目目标']]
    return dict(adjusted=edits,retained=retained,overlap=pairs,overflow=overflow,checks=checks)

def public_json(d,path,source):
    """Preserve resolvable relative image references in the adapted edit source."""
    frozen=copy.deepcopy(d)
    initial=json.loads(source.read_text(encoding="utf-8-sig"))
    # Re-expand chart vectors from the current data on every redraw. Generated labels
    # and density keys have no source-array position and must not shift palette tokens.
    for collection in ('nodes','edges'):
        indexed={element["id"]:element for element in frozen[collection]}
        frozen[collection]=[]
        for src in initial[collection]:
            dst=indexed[src["id"]]
            if src.get("kind")=="chart":
                dst=copy.deepcopy(src)
            if collection=="edges":
                dst.update(source=src["source"],target=src["target"])
            frozen[collection].append(dst)
            for key in ('color','stroke','fill'):
                if str(src.get(key,'')).startswith('@'):
                    dst[key]=src[key]
    for e in frozen['edges']:e.pop('points',None)
    for i,n in enumerate(frozen['nodes']):
        if n['kind']=='image':
            f=Path(n['path'])
            target=path.parent/f'asset_{i:03d}{f.suffix}'
            shutil.copyfile(f,target)
            n['path']=target.name
    save_data(path,frozen)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source',type=Path,nargs='?')
    ap.add_argument('--journal',nargs='+',required=True,help="JoH, JoH:RS, ESSD, RS, HESS or all")
    ap.add_argument('--plan',action='store_true')
    ap.add_argument('--out',type=Path)
    ap.add_argument('--width-mm',type=float)
    ap.add_argument('--number',type=int,default=1)
    ap.add_argument('--panels',type=int)
    ap.add_argument('--maps',type=int)
    ap.add_argument('--kind',choices=['line','photo','combination'],default='combination')
    ap.add_argument('--audit-python')
    ap.add_argument('--no-fit',action='store_true')
    ap.add_argument('--submission-zip',action='store_true',
                    help='Create a figure-only ZIP for profiles with an archive stage. Default: files only.')
    ap.add_argument('--strict',action='store_true')
    import ppt_fit
    ppt_fit.add_args(ap)
    a=ap.parse_args()
    try:profiles=select(a.journal)
    except ValueError as exc:ap.error(str(exc))
    if len(set(p['code'] for p in profiles))!=len(profiles):ap.error('Duplicate journals')
    if a.width_mm is not None and not 1<=a.width_mm<=1500:ap.error('Invalid width')
    if a.number<1:ap.error('Use a positive figure number')
    if a.plan:
        for p in profiles:
            print(p['code'],p['name'],a.width_mm or p['width_mm'],'mm',p['primary'],p['target_pt'],'pt')
            print(*p['notes'],*p['review'],p['url'],sep='\n')
        return
    if not a.source or not a.out:ap.error('Need input layout and a fresh --out directory')
    if a.out.exists() and any(a.out.iterdir()):ap.error('Use a new folder to preserve existing edits')
    import render, vector_export
    original=render.read(a.source.resolve())
    ppt_fit.cli_page(original,a)
    ppt_fit.project(original)
    try:
        preflight(original,strict=a.strict)
    except ValueError as exc:
        ap.error(str(exc))
    probe=audit_python(a.audit_python)
    panels=a.panels if a.panels is not None else original.get('panels',0)
    maps=a.maps if a.maps is not None else original.get('maps',0)
    if not 0<=panels<=26 or maps<0:ap.error('Review panel or map count')
    a.out.mkdir(exist_ok=True,parents=True)
    master=a.out/'editable'
    master.mkdir()
    stem=master/'flow'
    # The fit pass only changes lettering. Share slides across identical adjustments.
    variants={}
    checks=[(original,stem,1)]
    render.mx_export.export(original,stem.with_suffix('.drawio'))
    vector_export.export(original,stem.with_suffix('.svg'),stem.with_suffix('.pdf'))
    render.preview(original,stem,probe)
    public_json(original,stem.with_suffix('.json'),a.source)
    rows=[];error=False
    for p in profiles:
        dest=a.out/p['code'];dest.mkdir()
        width=a.width_mm or p['width_mm']
        d=copy.deepcopy(original)
        state=fit(d,width,p['target_pt'],not a.no_fit)
        visual=render.architecture_check(d,dest,width,p['target_pt'])
        if visual:
            state['visual_status']=visual
        page=1
        if state['adjusted']:
            signature=tuple(tuple(item) for item in state['adjusted'])
            if signature not in variants:
                variants[signature]=(len(variants)+2,[],d)
            page,names,_=variants[signature]
            names.append(p['code'])
        state['pptx_slide']=page
        state.update(width_mm=width,source_sha256=hashlib.sha256(a.source.read_bytes()).hexdigest(),
                     source=a.source.name,journal=p['code'],primary=p['primary'],maps=maps,panels=panels)
        save_data(dest/'build.json',state)
        save_data(dest/'profile.json',p)
        name=p['filename'].format(n=a.number)
        pdf=dest/(name+'.pdf')
        # Source units stay unchanged so that positioning and marker geometry are conserved.
        vector_export.export(d,dest/(name+'.svg'),pdf,width_mm=width)
        if state['adjusted']:
            local=dest/'editable';local.mkdir()
            localstem=local/'flow'
            render.mx_export.export(d,localstem.with_suffix('.drawio'))
            public_json(d,localstem.with_suffix('.json'),a.source)
            for e in ['.svg','.pdf']:shutil.copyfile(pdf.with_suffix(e),localstem.with_suffix(e))
        cmd=[probe,'-B','-X','utf8',str(ROOT/'scripts'/'audit.py'),str(pdf),'--build','--out',str(dest),
             '--journal',p['code'],'--width-mm',str(width),'--kind',a.kind,'--panels',str(panels),'--maps',str(maps)]
        if a.strict:cmd.append('--strict')
        if a.submission_zip and p['archive']:cmd.append('--submission-zip')
        proc=subprocess.run(cmd)
        if proc.returncode and not (dest/'audit.json').exists():raise RuntimeError(f"Preflight failed in {dest}")
        if state['adjusted']:
            shutil.copyfile(pdf.with_suffix('.png'),localstem.with_suffix('.png'))
            checks.append((d,localstem,page))
        error=error or proc.returncode!=0
        audit=json.loads((dest/'audit.json').read_text(encoding='utf8'))
        rows.append(dict(code=p['code'],file=audit['file'],package='figures.zip' if a.submission_zip and p['archive'] else audit['file'],
                         status=audit['status'],summary=audit['summary'],metrics=audit['measurements'],
                         fixes=len(state['adjusted']),manual=audit['review'],pptx_slide=page))
    deck=stem.with_suffix('.pptx')
    render.ppt_export.export(original,deck,variants=[(' / '.join(names),layout)
                                                     for _,names,layout in variants.values()])
    for diagram,localstem,page in checks:
        render.verify(diagram,localstem,deck=deck,slide=page)
    save_data(a.out/'summary.json',rows)
    print('Source edits preserved. See summary.json and <journal>/audit.md.')
    if error:sys.exit(2)
if __name__=='__main__':main()
