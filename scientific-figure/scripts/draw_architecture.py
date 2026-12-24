"""Build one editable architecture figure from a validated, project-owned model_spec.json."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from architecture.layout import compose
from architecture.model_spec import load
from architecture.planner import plan, PATTERNS
from profiles import profile, save_data
import render
import ppt_fit
import vector_export
from visual_audit import analyze, write_report

SCRIPTS = Path(__file__).resolve().parent


def severity(report):
    """Do not reward a diagram simply for having less text or fewer elements."""
    issues=report['issues']
    geometry={'edge_text_hits','text_overlaps','edge_group_hits','small_type','edge_crossings'}
    return (sum(x['severity']=='error' for x in issues),
            sum(x['code'] in geometry for x in issues),
            sum(x['severity']=='warning' for x in issues))


def candidates(spec,folder,*,layout='auto',references=(),width_mm=190,min_pt=7,preview=False):
    """Compare only compatible views. An explicit layout takes precedence."""
    ranking=plan(spec,layout,references)
    selected=[]
    trials=[]
    for candidate in ranking['candidates']:
        name=candidate['name']
        if layout!='auto' and not preview and name!=layout:
            continue
        entry=dict(candidate)
        trials.append(entry)
        try:
            canvas,design=compose(spec,name,references)
            canvas.spec['width_mm']=width_mm
            path=canvas.save(folder/name/'layout.json')
            data=render.read(path)
            report=analyze(data,width_mm=width_mm,min_pt=min_pt)
            write_report(report,path.parent)
            entry.update(status=report['status'],metrics=report['metrics'],
                         flags=[i['code'] for i in report['issues']])
            if preview:
                stem=folder/name/'preview'
                vector_export.export(data,stem.with_suffix('.svg'),stem.with_suffix('.pdf'),width_mm=width_mm)
                render.preview(data,stem)
            if layout=='auto' or layout==name:
                selected.append((severity(report),-candidate['priority'],name,design,report))
        except ValueError as error:
            entry.update(status='invalid',error=str(error))
            if name==layout:
                raise
    if not selected:
        raise ValueError('No compatible drawing: '+str([(v['name'],v.get('error')) for v in trials]))
    _,_,name,design,report=min(selected,key=lambda x:x[:2])
    design.update(trials=trials,requested=layout,width_mm=width_mm,min_pt=min_pt)
    if report['status']=='fail':
        raise ValueError('Logical graph check failed: '+str(report['issues']))
    return name,design,report


def build(args):
    spec=load(args.spec)
    refs=args.reference if args.reference is not None else spec.get('references',[])
    if not isinstance(refs,list) or any(not isinstance(k,str) for k in refs):
        raise ValueError('references must be a list of case IDs')
    journal=profile(args.journal) if args.journal else None
    width=args.width_mm or (journal['width_mm'] if journal else 190)
    pt=journal['target_pt'] if journal else 7
    out=args.out.resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError('Use a new or empty output folder to protect previous edits.')
    if args.width_mm is not None and not 1<=args.width_mm<=1500:
        raise ValueError('Invalid width')
    if out.is_relative_to(SCRIPTS.parent):
        raise ValueError('Use a project output path outside the installed skill.')
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='arch-') as tmp:
        work=Path(tmp)
        selected,design,report=candidates(spec,work,layout=args.layout,references=refs,
            width_mm=width,min_pt=pt,preview=args.preview_all)
        if args.strict and report['status']!='pass':
            raise ValueError('Visual review requested: '+str(report['issues']))
        bundle=work/'result'
        src=bundle/'source'
        src.mkdir(parents=True)
        save_data(src/'decisions.json',design)
        shutil.copyfile(args.spec,src/'model_spec.json')
        layout=src/'layout.json'
        shutil.copyfile(work/selected/'layout.json',layout)
        scene=json.loads(layout.read_text(encoding="utf8"))
        ppt_fit.cli_page(scene,args)
        if scene.get("pptx"):
            save_data(layout,scene)
        write_report(report,bundle)
        if args.preview_all:
            for entry in design['trials']:
                if entry['status']=='invalid':
                    continue
                name=entry['name']
                path=work/name
                dst=src/'candidates'/name
                dst.mkdir(parents=True)
                for f in ('preview.png','layout.json','visual_audit.md','visual_audit.json'):
                    shutil.copyfile(path/f,dst/f)
        if not args.layout_only:
            stage=work/'rendered'
            cmd=[sys.executable,'-B','-X','utf8']
            if journal:
                subprocess.run(cmd+[str(SCRIPTS/'publish.py'),str(layout),'--out',str(stage),
                    '--journal',journal['code'],'--width-mm',str(width)],check=True)
                j=stage/journal['code']
                summary=json.loads((stage/'summary.json').read_text(encoding='utf8'))[0]
                art=j/Path(summary['file']).stem
                if not art.with_suffix('.pdf').is_file():
                    art=next(j.glob('*.pdf')).with_suffix('')
                master=stage/'editable'/'flow'
                drawio=j/'editable'/'flow.drawio'
                if not drawio.is_file():
                    drawio=master.with_suffix('.drawio')
                review=src/'journal'
                review.mkdir()
                for f in ('build.json','audit.md','audit.json','profile.json','visual_audit.md','visual_audit.json'):
                    shutil.copyfile(j/f,review/f)
                # File names at the public entry point differ from internal journal names.
                for f in ('audit.md','audit.json'):
                    audit=review/f
                    audit.write_text(audit.read_text(encoding='utf8').replace(
                        summary['file'],'architecture'+Path(summary['file']).suffix),encoding='utf8')
                for f in ('visual_audit.md','visual_audit.json'):
                    shutil.copyfile(j/f,bundle/f)
                if args.strict and json.loads((bundle/'visual_audit.json').read_text(encoding='utf8'))['status']!='pass':
                    raise ValueError('Post-fit visual review needed')
            else:
                subprocess.run(cmd+[str(SCRIPTS/'render.py'),str(layout),'--out',str(stage)],check=True)
                master=art=stage/'flow'
                drawio=master.with_suffix('.drawio')
            for ext in ('.svg','.pdf','.png'):
                shutil.copyfile(art.with_suffix(ext),bundle/('architecture'+ext))
            shutil.copyfile(master.with_suffix('.pptx'),bundle/'architecture.pptx')
            shutil.copyfile(drawio,bundle/'architecture.drawio')
        out.mkdir(exist_ok=True)
        if any(out.iterdir()):
            raise ValueError('Output folder changed while rendering. Existing work preserved.')
        for item in bundle.iterdir():
            item.rename(out/item.name)
    print('Selected',selected,'|',len(design['nodes']),'model nodes |',report['status'],'|',out)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('spec',type=Path)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--layout',default='auto',choices=['auto',*PATTERNS])
    ap.add_argument('--journal')
    ap.add_argument('--reference',nargs='+',help='Optional case IDs, e.g. 04-03 07-086')
    ap.add_argument('--width-mm',type=float,help='Review width. With --journal this sets the PDF width.')
    ap.add_argument('--preview-all',action='store_true',help='Keep alternative layout previews and checks under source/')
    ap.add_argument('--layout-only',action='store_true')
    ap.add_argument('--strict',action='store_true',help='Require the selected layout to have no visual warnings')
    ppt_fit.add_args(ap)
    args=ap.parse_args()
    try:
        build(args)
    except (OSError,KeyError,ValueError) as exc:
        ap.error(str(exc))


if __name__=='__main__':
    main()
