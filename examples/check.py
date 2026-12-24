"""Local smoke test with invented inputs. No uploads or checkpoint files."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse, json, os, subprocess, sys
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
scripts = root / 'scientific-figure' / 'scripts'
layout = root / 'examples' / 'fusion.json'
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--journals', action='store_true', help='check all five profiles as well')
p.add_argument('--geo', action='store_true', help='also render a map and rebuild from the exported source')
args = p.parse_args()

def run(name, *options):
    subprocess.run([sys.executable, '-B', '-X', 'utf8', str(scripts/name), *map(str, options)], check=True)

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

with TemporaryDirectory(prefix='scientific-figure-') as tmp:
    work = Path(tmp)
    run('build_atlas.py','--check')
    found=json.loads(subprocess.check_output(
        [sys.executable,'-B','-X','utf8',str(scripts/'cases.py'),'--id','01-25','07-086',
         '--library',str(work),'--json'],encoding='utf8'))
    require([c['id'] for c in found]==['01-25','07-086'] and not any(c['file'] for c in found),
            'Metadata lookup without a local library failed')
    require('attention_map' in found[1]['components'],'Missing component mapping')
    # Unit tests import rasterio directly. Match geomap.py's lookup in a Windows
    # venv even if a separate PostGIS installation set a stale PROJ_LIB.
    test_env = os.environ.copy()
    proj = Path(sys.prefix)/'Lib/site-packages/rasterio/proj_data'
    if (proj/'proj.db').is_file() and not test_env.get('PROJ_DATA'):
        test_env['PROJ_DATA'] = str(proj)
    subprocess.run([sys.executable,'-B','-X','utf8','-m','unittest','discover',
                    '-s',str(scripts),'-p','test_*.py'],check=True,env=test_env)
    run(root/'examples'/'reproduction_demo.py','--out',work/'reproduction')
    # The demo exercises the Python API. Test default grouped formulas on a fitted slide as well.
    cli=work/'cli'
    run('reproduce.py','build',work/'reproduction'/'source'/'layout.json','--out',cli,
        '--pptx-size','wide','--pptx-margin','2')
    objects=json.loads((cli/'review'/'objects.json').read_text(encoding='utf8'))
    require(objects['grouped_math']==['maximum','ratio'] and not objects['native_math'],
            'Default CLI output must use editable formula groups')
    run('architecture_gallery.py','--output',work/'gallery.json')
    run('render.py',work/'gallery.json','--out',work/'gallery')
    run('render.py', layout, '--out', work/'diagram')
    # Native charts, separate editable workbooks and scaled axes on a real target page.
    run('render.py',scripts.parent/'assets'/'native_charts.json','--out',work/'native',
        '--strict','--pptx-like',work/'diagram'/'flow.pptx')
    with ZipFile(work/'native'/'flow.pptx') as deck:
        require(len([p for p in deck.namelist() if p.endswith('.xlsx')])==3,
                'Missing native Excel data')
        require(len([p for p in deck.namelist() if p.startswith('ppt/charts/chart')
                     and p.endswith('.xml')])==3,'Missing editable charts')
    # Full automatic architecture export, including two alternate previews.
    sys.path.insert(0, str(scripts))
    from test_auto_layout import example
    spec = work/'model_spec.json'
    spec.write_text(json.dumps(example()),encoding='utf8')
    auto = work/'auto'
    run('draw_architecture.py',spec,'--out',auto,'--preview-all','--journal','JoH',
        '--pptx-like',cli/'figure.pptx')
    from ppt_fit import page_size
    for f in [cli/'figure.pptx',auto/'architecture.pptx']:
        require(page_size(f)==(1280,720),f'Wrong destination size: {f}')
    report = json.loads((auto/'visual_audit.json').read_text(encoding='utf8'))
    require(report['metrics']['flow_missing']==0,'Model connections missing after journal fit')
    require(len(list((auto/'source'/'candidates').glob('*/preview.png')))==3,
            'Expected previews of all three layouts')
    for ext in ('pptx','drawio','svg','pdf','png'):
        for group,stem in [('diagram','flow'),('gallery','flow'),('reproduction','figure'),
                           ('cli','figure'),('auto','architecture'),('native','flow')]:
            output = work/group/(stem+'.' + ext)
            require(output.is_file() and output.stat().st_size>0, f'Missing {output.name}')
            if ext=='pptx':
                require(list((work/group).rglob('*.pptx'))==[output], f'Extra PPTX in {group}')
    if args.journals:
        folder = work/'journals'
        run('publish.py', layout, '--journal', 'all', '--out', folder, '--strict')
        summary = json.loads((folder/'summary.json').read_text(encoding='utf8'))
        deck=folder/'editable'/'flow.pptx'
        require(list(folder.rglob('*.pptx'))==[deck], 'Expected a single journal deck')
        pages={():1}
        for row in summary:
            build=json.loads((folder/row['code']/'build.json').read_text(encoding='utf8'))
            key=tuple(map(tuple,build['adjusted']))
            require(row['pptx_slide']==build['pptx_slide']==pages.setdefault(key,len(pages)+1),
                    'Journal page mismatch')
        with ZipFile(deck) as ppt:
            slides=[s for s in ppt.namelist() if s.startswith('ppt/slides/slide') and s.endswith('.xml')]
            require(len(slides)==len(pages), 'Expected one slide per distinct layout')
        codes = {item['code'] for item in summary}
        require({'JoH', 'JoH-RS', 'RS', 'HESS', 'ESSD'} <= codes, 'Missing journal')
        for item in summary:
            require(item['package']==item['file'], 'Unexpected archive in summary')
            require((folder/item['code']/item['file']).is_file(), 'Missing primary file')
    if args.geo:
        import xml.etree.ElementTree as ET
        from math import isclose
        from PIL import Image
        export=work/'geo'
        run('geomap.py','--demo','--journal','HESS','--out',export)
        src=export/'source'
        recovered=work/'redraw'
        run(src/'code'/'scripts'/'geomap.py',src/'map.json','--out',recovered)
        report=json.loads((src/'checks.json').read_text(encoding='utf8'))
        second=json.loads((recovered/'source'/'checks.json').read_text(encoding='utf8'))
        require(report['synthetic'] and report['period']=='2022-04','Unexpected demo record')
        require(report['levels']==second['levels'] and len(report['products'])==2,'Scale or layer mismatch')
        require(not report['journal']['summary']['不符'],'Map journal check failed')
        for i,product in enumerate(report['products']):
            other=second['products'][i]
            require(0<product['coverage_percent']<100,'Demo should include no-data cells')
            for key in ['mean','valid_cells','missing_cells','coverage_percent']:
                require(isclose(product[key],other[key],abs_tol=1e-8),f'Redraw differs on {key}')
        for folder in [export,recovered]:
            for ext in ['pdf','pptx','drawio','svg','png']:
                require(len(list(folder.glob('*.'+ext)))==1,'Unexpected geographic file count')
            mark=ET.parse(folder/'f01.svg')
            require(mark.findall('.//{*}text') and not mark.findall('.//{*}image'),'Rasterized SVG')
            with ZipFile(folder/'f01.pptx') as ppt:
                slide=ET.fromstring(ppt.read('ppt/slides/slide1.xml'))
                require(slide.findall('.//{*}custGeom') and not slide.findall('.//{*}pic'),'Rasterized slide')
            with Image.open(folder/'f01.png') as im:
                require(im.mode=='RGB' and im.info['dpi'][0]>599,'Map PNG encoding')
            require(not list(folder.rglob('*.tif*')),'Unexpected TIFF output')
    require(not list(work.rglob('*.zip')), 'Unexpected ZIP output')
print('Smoke test passed.')
