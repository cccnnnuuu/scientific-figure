"""Validate shared map settings, prepare portable inputs, and export a single figure."""
import hashlib
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import warnings

import numpy as np
from shapely.geometry import mapping

from . import inputs, analysis, layers, layout, canvas
from ._vendor import plot_function as pf
from profiles import profile,save_data

HERE=Path(__file__).resolve().parent
SETTING={'title','variable','unit','boundary','layers','period','language','levels','palette',
         'profile_limits','extent','marginals','spread','map_key','missing_color','width_mm',
         'dpi','journal','stem','synthetic','reference_period'}
LAYER={'name','path','variable','band','sel','isel','latitude','longitude','product',
       'scale','offset','nodata','unit','period','transform','shape'}


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1<<20),b''):
            h.update(block)
    return h.hexdigest()


def load(path,journal):
    cfg=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(cfg,dict) or set(cfg)-SETTING:
        raise ValueError(f'Expected a map object. Allowed keys: {sorted(SETTING)}')
    for key in ['title','variable','unit','boundary']:
        if not isinstance(cfg.get(key),str) or not cfg[key].strip():
            raise ValueError('Missing '+key)
    rows=cfg.get('layers')
    if not isinstance(rows,list) or not 1<=len(rows)<=4:
        raise ValueError('Choose 1 to 4 layers for this figure.')
    names=set()
    for d in rows:
        if not isinstance(d,dict) or set(d)-LAYER:
            raise ValueError(f'Allowed layer keys: {sorted(LAYER)}')
        if not all(isinstance(d.get(k),str) and d[k].strip() for k in ['name','path']):
            raise ValueError('Each layer requires a name and path')
        if d['name'] in names:
            raise ValueError('Use distinct layer names')
        names.add(d['name'])
    declared={it['period'] for it in rows if it.get('period')}
    if not cfg.get('period') and declared:
        if len(declared)>1 or not all(d.get('period') for d in rows):
            raise ValueError('Declare one shared period for the comparison.')
        cfg['period']=declared.pop()
    cfg.setdefault('period','')
    if not isinstance(cfg['period'],str):
        raise ValueError('Use a string for period')
    for opt in ('marginals','map_key','spread','synthetic'):
        if opt in cfg and not isinstance(cfg[opt],bool):
            raise ValueError(f'{opt} must be true or false')
    p=profile(journal or cfg.get('journal')) if journal or cfg.get('journal') else None
    cfg.setdefault('language','en' if p else 'zh')
    if cfg['language'] not in ('zh','en'):
        raise ValueError('language must be zh or en')
    if p:
        cfg.update(journal=p['code'],target_pt=p['target_pt'])
        cfg.setdefault('width_mm',p['width_mm'])
    cfg.setdefault('map_key',bool(p))
    cfg.setdefault('dpi',max(p['flat_dpi'],p['dpi']['combination']) if p else 600)
    cfg.setdefault('stem',p['filename'].format(n=1) if p else 'map')
    if not re.fullmatch(r'[\w-]+',cfg['stem']):
        raise ValueError('Use only letters, numbers, hyphens or underscores for stem.')
    if not isinstance(cfg['dpi'],int) or not 72<=cfg['dpi']<=2400:
        raise ValueError('dpi must be an integer in [72, 2400].')
    if 'width_mm' in cfg and not 0<float(cfg['width_mm'])<=600:
        raise ValueError('Invalid figure width')
    if 'width_mm' in cfg:
        cfg['width_mm']=float(cfg['width_mm'])
    return cfg,p


def prepare(cfg,base):
    path=base/Path(cfg['boundary']).expanduser()
    cfg['polygon']=inputs.read_boundary(path)
    sources=[path]
    if path.suffix.lower()=='.shp':
        sources.extend(f for f in path.parent.iterdir() if f.stem==path.stem and
                       f.suffix.lower() in {'.shx','.dbf','.prj','.cpg'})
    records=[{'file':p.name,'sha256':sha(p)} for p in sources]
    items=[]
    for entry in cfg['layers']:
        path=base/Path(entry['path']).expanduser()
        field=inputs.read_grid(entry,base,cfg['period'],cfg['unit'])
        item=analysis.analyse(field,cfg['polygon'])
        item['detail'].update(name=entry['name'],file=path.name,sha256=sha(path),
                    options={k:v for k,v in entry.items() if k not in ('path','name')})
        items.append(item)
    return items,records


def redraw(out,cfg,items,style,audit):
    """Keep only the clipped native arrays and the WGS84 boundary, not source rasters."""
    out.mkdir()
    opts={k:v for k,v in cfg.items() if k in SETTING}
    opts.update(boundary='region.geojson',layers=[],levels=style['levels'].tolist(),
                palette=style['colors'],missing_color=style['missing'])
    save_data(out/'region.geojson',mapping(cfg['polygon']))
    for n,it in enumerate(items,1):
        field=it['field']
        name=f'field_{n}.csv'
        # Include empty rows and columns so all grid centres can be recovered.
        field.to_dataframe(name='value').reset_index().to_csv(
            out/name,columns=['lon','lat','value'],index=False,float_format='%.17g')
        opts['layers'].append({'name':field.name,'path':name})
    save_data(out/'map.json',opts)
    analysis.write_marginals(items,out/'marginals.csv',cfg['period'],cfg['unit'])
    scripts=out/'code'/'scripts'
    scripts.mkdir(parents=True)
    for file in ['geomap.py','profiles.py']+(['audit.py'] if audit else []):
        shutil.copyfile(HERE.parent/file,scripts/file)
    module=scripts/HERE.name
    module.mkdir()
    # Copy only source files needed to redraw. Never copy unrelated user data.
    for path in [*HERE.glob('*.py'),HERE/'requirements.txt',HERE/'_vendor/NOTICE',
                 HERE/'_vendor/plot_function/LICENSE',*(HERE/'_vendor/plot_function').glob('*.py')]:
        if path.name.startswith('test_'):
            continue
        target=module/path.relative_to(HERE)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,target)
    journals=scripts.parent/'journals'
    journals.mkdir()
    shutil.copyfile(HERE.parents[1]/'journals'/'profiles.json',journals/'profiles.json')
    (out/'README.md').write_text(
        '# Rebuild this figure\n\nRun from this directory with Python 3.10+ and the original fonts.\n\n'
        '~~~sh\npython -m pip install -r code/scripts/geospatial/requirements.txt\n'
        'python code/scripts/geomap.py map.json --out ../redraw\n~~~\n\n'
        'The CSV files contain native grid centres after masking and unit conversion. '
        'Blank values have no observations. The boundary is in WGS84. '
        'Use the original files for any wider region. Source hashes and selection settings '
        'are recorded in checks.json. The bundled plot-function license is in '
        'code/scripts/geospatial/_vendor/plot_function/LICENSE.\n',encoding='utf8')


def generate(config,out,journal=None):
    config=Path(config).resolve()
    out=Path(out).absolute()
    if out.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir()))):
        raise FileExistsError(f'Choose a new or empty output folder. Existing files preserved: {out}')
    cfg,p=load(config,journal)
    items,sources=prepare(cfg,config.parent)
    style=layers.common_style(items,cfg)
    out.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(prefix='map-build-',dir=out.parent) as folder:
        folder=Path(folder)
        stem=folder/cfg['stem']
        with warnings.catch_warnings(),pf.journal.journal_style(**{
            'pdf.fonttype':42,'svg.fonttype':'none','path.simplify':False,'savefig.bbox':None,
            'text.usetex':False,'svg.hashsalt':'geospatial'}):
            warnings.filterwarnings('error',message='Glyph .* missing from font.*')
            scene,extent,width=layout.design(cfg,items,style)
            drawing=canvas.render(scene,stem,width,cfg['dpi'])
        src=folder/'source'
        redraw(src,cfg,items,style,bool(p))
        report=dict(variable=cfg['variable'],unit=cfg['unit'],period=cfg['period'],
             reference_period=cfg.get('reference_period'),synthetic=cfg.get('synthetic',False),
             plot_function=pf.__version__,crs='EPSG:4326',boundary=sources,
             bounds_wsen=cfg['polygon'].bounds,extent_wesn=extent,
             scale_latitude=(extent[2]+extent[3])/2,levels=style['levels'].tolist(),
             palette=style['colors'],missing_color=style['missing'],
             profile_limits=style['profile_limits'],weight='WGS84 cell intersection area in m2',
             spread='within-band weighted population SD',drawing=drawing,
             products=[it['detail'] for it in items])
        if p:
            from audit import inspect,write_report
            target=stem.with_suffix('.'+p['primary'])
            pdf=stem.with_suffix('.pdf') if p['primary']=='png' else None
            n=len(items)
            rec=inspect(target,p,width,panels=n,maps=n,pdf_source=pdf)
            write_report(rec,folder)
            report['journal']={'code':p['code'],'status':rec['status'],'summary':rec['summary']}
        save_data(src/'checks.json',report)
        out.mkdir(exist_ok=True)
        if any(out.iterdir()):
            raise FileExistsError('Output changed during rendering, no files replaced.')
        # A Windows temporary directory can carry an owner-only DACL. New files
        # must inherit the chosen destination's permissions, not that private DACL.
        # Exclusive creation also preserves edits made during a concurrent export.
        for entry in sorted(folder.rglob('*')):
            dest=out/entry.relative_to(folder)
            if entry.is_dir():
                dest.mkdir()
            else:
                with entry.open('rb') as reader, dest.open('xb') as writer:
                    shutil.copyfileobj(reader, writer)
    print(f"{len(items)} panel(s), plot-function {pf.__version__} -> {out}")
    for it in items:
        d=it['detail']
        print(f"{d['name']}  n={d['valid_cells']}  coverage={d['coverage_percent']:.3f}%  mean={d['mean']:.5g} {cfg['unit']}")
    return report
