"""Measure a bitmap, compile a human-confirmed editable layout, and compare independent renders."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from reproduction import DEFAULT_PPT_MATH
from reproduction.measure import bitmap, digest, compile_nodes
from reproduction.review import compare, inspect


def save(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')


def scan(source,out,*,page=None,clip=None,dpi=None):
    from reproduction import detect
    paper=None
    if source.suffix.lower()=='.pdf':
        from reproduction.paper import read_page
        image,paper=read_page(source,page,clip,180 if dpi is None else dpi)
    else:
        if any(v is not None for v in (page,clip,dpi)):
            raise ValueError('--page, --clip and --dpi apply to PDF input only')
        image=bitmap(source)
    if min(image.size)<16:
        raise ValueError('Choose a larger source image')
    folder=out/'source'
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError('Scan requires a new source directory')
    report=detect.analyze(image)
    if paper is not None:
        report['pdf']=paper
    hash_rgb=report['source_rgb_sha256']=digest(image)
    folder.mkdir(parents=True,exist_ok=True)
    image.save(folder/'reference.png')
    save(folder/'analysis.json',report)
    (out/'review').mkdir(exist_ok=True)
    detect.overlay(image,report).save(out/'review'/'measurements.png')
    nodes=[]
    for i,hit in enumerate(report['boxes'],1):
        x,y,right,bottom=hit['box']
        nodes.append(dict(id=f'box_{i}',kind='rect',x=x,y=y,w=right-x,h=bottom-y,
                          lw=hit['width'],stroke=hit['stroke'],fill=hit['fill']))
    plan=dict(name=source.stem,width=image.width,height=image.height,font='Arial',
              source_rgb_sha256=hash_rgb,draft=True,nodes=nodes,edges=[])
    save(folder/'draft.json',plan)
    save(folder/'layout.json',plan)
    print(f"Scan: {len(nodes)} box candidates and {len(report['lines'])} segments. "
          'Transcribe labels, verify links and set draft=false after reviewing layout.json.')
    return plan


def resize(spec):
    """Keep original design coordinates until the complete scene is ready to render."""
    w,h=spec['width'],spec['height']
    factor=min(1.,5375./max(w,h))
    factor=max(factor,96./min(w,h))
    if max(w,h)*factor>5376:
        raise ValueError('Extreme aspect ratio. Split into multiple figure panels.')
    if factor==1:
        return 1.
    for key in ('width','height'):
        spec[key]*=factor
    for n in spec['nodes']:
        for k in ('x','y','w','h','size','radius','lw'):
            if k in n:
                n[k]*=factor
        if 'parts' in n:
            n['parts']=[[[x*factor,y*factor] for x,y in part] for part in n['parts']]
    for e in spec['edges']:
        e['via']=[[x*factor,y*factor] for x,y in e.get('via',[])]
        e['lw']=e.get('lw',2)*factor
    return factor


def build(layout,out,name='figure',force=False,ppt_math=DEFAULT_PPT_MATH,*,page=None):
    import render
    import ppt_fit
    from reproduction import equations
    if ppt_math not in ('office','group'):
        raise ValueError('Choose office or group for PowerPoint equations')
    if not re.fullmatch(r'[\w-]+',name):
        raise ValueError('Use a filename stem with letters, digits, _ and -')
    plan=json.loads(layout.read_text(encoding='utf-8-sig'))
    if plan.get('draft',False) is not False:
        raise ValueError('Review the draft, remove false candidates and set draft=false in the working layout')
    if not plan.get('nodes'):
        raise ValueError('Empty scene')
    if not force and (any((out/(name+'.'+ext)).exists() for ext in render.EXTS)
                      or (out/'source'/'scene.json').exists()):
        raise FileExistsError('An output already exists. Preserve edits with a new --out.')
    base=layout.resolve().parent
    ref=base/'reference.png'
    image=bitmap(ref)
    if any('snap' in n for n in plan['nodes']):
        scan_data=json.loads((base/'analysis.json').read_text(encoding='utf8'))
        if ('source_rgb_sha256' in scan_data and scan_data['source_rgb_sha256']!=digest(image)):
            raise ValueError('Frame measurements refer to a different image. Scan the reference again.')
        plan['detected_boxes']=scan_data['boxes']
    out.mkdir(parents=True,exist_ok=True)
    source=out/'source'
    if source.resolve()!=base and source.exists() and any(source.iterdir()):
        raise FileExistsError('Use a new output folder to preserve existing source files')
    with TemporaryDirectory(dir=out) as t:
        tmp=Path(t)
        src=tmp/'source'
        src.mkdir()
        spec,record=compile_nodes(plan,image,src)
        formula_ids=[n['id'] for n in spec['nodes'] if n['kind']=='formula']
        record['source_rgb_sha256']=digest(image)
        record['layout_to_page']=resize(spec)
        if page is not None:
            ppt_fit.cli_page(spec,page)
            if spec.get('pptx'):
                record['pptx']=spec['pptx']
        if formula_ids:
            expanded=equations.expand(spec)
        else:
            expanded=deepcopy(spec)
        save(src/'scene.json',expanded)
        resolved=render.read(src/'scene.json')
        render.preflight(resolved)
        stem=tmp/name
        render.ppt_export.export(resolved,stem.with_suffix('.pptx'))
        render.mx_export.export(resolved,stem.with_suffix('.drawio'))
        render.vector_export.export(resolved,stem.with_suffix('.svg'),stem.with_suffix('.pdf'))
        render.preview(resolved,stem)
        render.verify(resolved,stem)
        if formula_ids and ppt_math=='office':
            equations.native(stem.with_suffix('.pptx'),ppt_fit.project(spec))
        report=inspect(stem,resolved,formula_ids,ppt_math)
        report['transcribed_labels']=[n['id'] for n in spec['nodes'] if n.get('text')]
        report.pop('text_labels',None)
        if plan.get('orthogonal',False) and report['ppt_diagonals']:
            raise ValueError('Expected only orthogonal connectors')
        review=tmp/'review'
        stats=compare(ref,stem.with_suffix('.png'),review)
        save(review/'objects.json',report)
        save(review/'measurements.json',record)
        if source.resolve()!=base:
            for f in [ref,layout,base/'analysis.json',base/'draft.json']:
                if f.exists():
                    shutil.copyfile(f,src/('layout.json' if f==layout else f.name))
        shutil.copytree(src,source,dirs_exist_ok=True)
        shutil.copytree(review,out/'review',dirs_exist_ok=True)
        for ext in render.EXTS:
            shutil.copyfile(stem.with_suffix('.'+ext),out/(name+'.'+ext))
    print(name, 'labels',len(report['transcribed_labels']),'math',len(formula_ids),ppt_math,
          'PPT segments',report['ppt_segments'],'images',len(report['rasters']),
          'RGB MAE',stats['rgb_mae'],'->',out.resolve())
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    cmds=parser.add_subparsers(dest='action',required=True)
    for key,desc in [('scan','measure a bitmap or PDF figure and create an editable draft'),('build','compile a checked layout'),
                     ('compare','compare an actual page export with the reference')]:
        p=cmds.add_parser(key,help=desc)
        p.add_argument('input',type=Path)
        if key=='scan':
            p.add_argument('--page',type=int,help='PDF page number, starting at 1')
            p.add_argument('--clip',type=float,nargs=4,metavar=('L','T','R','B'),
                           help='Displayed PDF page region in points from upper left')
            p.add_argument('--dpi',type=int,help='PDF sampling resolution (default: 180)')
        if key=='compare':
            p.add_argument('preview',type=Path)
        if key=='build':
            import ppt_fit
            ppt_fit.add_args(p)
            p.add_argument('--name',default='figure')
            p.add_argument('--ppt-math',choices=['group','office'],default=DEFAULT_PPT_MATH,
                           help='Editable text and line groups for WPS and PowerPoint (default), or opt in to native Office Math')
            p.add_argument('--force',action='store_true',help='replace generated outputs, scene and diagnostics')
        p.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    if args.action=='scan':
        scan(args.input,args.out,page=args.page,clip=args.clip,dpi=args.dpi)
    if args.action=='build':
        build(args.input,args.out,args.name,args.force,args.ppt_math,page=args)
    if args.action=='compare':
        print(json.dumps(compare(args.input,args.preview,args.out),indent=2))


if __name__=='__main__':
    main()
