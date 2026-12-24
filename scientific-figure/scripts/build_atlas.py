"""Build the offline atlas from the skill's two JSON indices. Standard library only."""
import argparse
import base64
from hashlib import sha256
import json
import tempfile
import math
import os
from pathlib import Path
import re
from urllib.parse import quote

from atlas_index import PARTS, paper_links, relative_png, suggest, verified_image, whole_cases

HOME = Path(__file__).resolve().parents[1]
DEFAULT = HOME / '科研绘图案例.html'
LEGACY = HOME / '科研图件选型图谱.html'
CATALOG = b'<script type="application/json" id="catalog">'
PREVIEW = b'<script type="application/octet-stream" id="preview-'
# Pin the supplied WebP blocks and the corresponding original-image IDs.
# Changes to templates, captions and notes do not require regenerating images.
PAYLOAD_SHA256 = '9a759c4436a3dd2b4bad115998df96d9cb167c79699639799f907835c1df6373'
SOURCES_SHA256 = '5f2ed40bb1222b86c120a1babc5af891e1e70015fe167a23998b6ba5273fd92e'



def local_file(base, relative, output):
    if not base:
        return None
    target = (base/relative).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        return None
    try:
        return quote(Path(os.path.relpath(target,output.parent)).as_posix(), safe='/')
    except ValueError:  # Different Windows drives, only for a private build.
        return target.as_uri()


def catalog(output=DEFAULT, library=None, papers=None):
    rows, seen = [],set()
    for file in ('cases.json','architecture_cases.json'):
        for case in json.loads((HOME/'references'/file).read_text(encoding='utf-8-sig'))['cases']:
            ident = case['id']
            if not re.fullmatch(r'0[1-7]-\d{2,}',ident) or ident in seen:
                raise ValueError('Invalid or duplicate id '+ident)
            seen.add(ident)
            row = {k:case[k] for k in ('id','name','category','scope','journal','pdf','page',
                    'fig','layout','tags','colors','note','ratio','width','height','role','model','domain',
                    'paper','batch','edition','doi','arxiv','proceedings','aliases','related') if k in case}
            if (not math.isfinite(row['ratio']) or row['ratio']<=0 or
                    any(not re.fullmatch('#[a-fA-F0-9]{6}',s) for s in row['colors'])):
                raise ValueError('Invalid aspect ratio or palette for '+ident)
            row.update(path=relative_png(case),parts=suggest(case),links=paper_links(case),sha256=case['sha256'])
            source = local_file(library,row['path'],output) if verified_image(library,case) else None
            if source:
                row['src']=source
            first_page=str(case['page']).split('–',1)[0]
            if case['pdf'].lower().endswith('.pdf') and first_page.isdigit():
                pdf = local_file(papers,case['pdf'],output)
                if pdf:
                    row['links']['本地 PDF'] = pdf+'#page='+first_page
            rows.append(row)
    if not rows:
        raise ValueError('Empty catalog')
    return whole_cases(rows)


def inert(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace(
        '<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')


def build(rows):
    assets=HOME/'assets'
    template=(assets/'atlas.template').read_text(encoding='utf8')
    def svg(name):
        # Git may change CRLF to LF. Embed the same UTF-8 bytes on either checkout.
        text=(assets/name).read_text(encoding='utf8')
        return 'data:image/svg+xml;base64,'+base64.b64encode(text.encode('utf8')).decode('ascii')
    values={'__PAYLOAD__':inert(rows),'__PARTS__':inert(PARTS),
            '__LIBRARY_UI__':(assets/'library.template').read_text(encoding='utf8'),
            '__SAMPLES__':inert([dict(id=k,name=label,layout=layout,note=note,src=svg(file))
                for k,label,layout,note,file in (
                    ('DEMO-1','空间降尺度与剖面对照','多图对照','对齐粗细网格，共用色标。用剖面标出两个尺度在相同位置的差异。','field.svg'),
                    ('DEMO-2','时间序列与热图','共享时间轴','把时间曲线和空间分区热图按同一条时间轴对齐，标明单位和缺测。','temporal.svg'),
                    ('DEMO-3','双分支特征融合','模型架构','并行绘制两路特征，标明各自的形状和汇合位置，保留输出维度。','fusion.svg'))]),
            '__GALLERY__':svg('architecture-gallery.svg')}
    for key in values:
        if template.count(key)!=1:
            raise ValueError('Expected a single '+key)
    return re.sub('|'.join(values),lambda match:values[match.group()],template)


def preview_blocks(rows, path):
    """Use the HTML itself as the only copy of the offline image assets."""
    stock=[r for r in rows if not r.get('user')]
    identities='\n'.join(sorted(r['id']+':'+r['sha256'] for r in stock))
    if sha256(identities.encode()).hexdigest()!=SOURCES_SHA256:
        raise ValueError('Case IDs or original digests changed. Review the matching previews first.')
    raw=path.read_bytes()
    begin=raw.find(PREVIEW)
    end=raw.find(CATALOG,begin)
    payload=memoryview(raw)[begin:end]
    if begin<0 or end<0 or sha256(payload).hexdigest()!=PAYLOAD_SHA256:
        raise ValueError('Missing or changed WebP preview block. Restore the full '+path.name+' from Git.')
    # A memoryview avoids copying the large base64 strings during matching.
    blocks={}
    pos=begin
    while pos<end:
        close=raw.index(b'</script>\n',pos)+len(b'</script>\n')
        ident=raw[pos+len(PREVIEW):raw.index(b'">',pos)].decode('ascii')
        blocks[ident]=memoryview(raw)[pos:close]
        pos=close
    if set(blocks)!={r['id'] for r in stock}:
        raise ValueError('Embedded preview IDs differ from the atlas index.')
    return blocks


def render_atlas(rows, *, live=False):
    """Prefer verified PNGs. Fill gaps in the built-in collection, never in personal records."""
    missing={r['id'] for r in rows if not r.get('user') and not r.get('src')}
    if missing:
        blocks=preview_blocks(rows,DEFAULT)
        rows=[dict(r,src='embedded:'+r['id'],previewOnly=True)
              if not r.get('user') and r['id'] in missing else r for r in rows]
    text=build(rows)
    if live:
        text=text.replace("connect-src 'none'", "connect-src 'self'",1)
        text=text.replace('<body>','<body data-live="1">',1)
    if not missing:
        return text.encode('utf8')
    head,marker,tail=text.encode('utf8').partition(CATALOG)
    if not marker:
        raise ValueError('Missing catalog marker in the template.')
    return b''.join([head,*(v for k,v in blocks.items() if k in missing),marker,tail])


def redirect():
    # Preserve deep links, including old panel numbers and #import.
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><title>科研选型图谱</title>
<a href="{DEFAULT.name}">打开科研绘图案例 · 1137 幅整图预览</a>
<script>location.replace("{DEFAULT.name}"+location.search+location.hash)</script>
</html>
"""


def verify_package(rows):
    if DEFAULT.read_bytes()!=render_atlas(rows):
        raise ValueError('Rebuild the full offline atlas with scripts/build_atlas.py.')
    if LEGACY.read_text(encoding='utf8')!=redirect():
        raise ValueError('Rebuild the compatibility entry with scripts/build_atlas.py.')


def publish_file(path, content, check):
    if path.is_file() and path.read_bytes()==content:
        return
    if check:
        raise ValueError('Rebuild '+str(path)+' with scripts/build_atlas.py')
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        try:
            f.write(content)
            f.close()
            temp.replace(path)
        finally:
            f.close()
            temp.unlink(missing_ok=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--check',action='store_true',help='Fail if the packaged atlas is stale')
    ap.add_argument('--library',type=Path,help='Optional private PNG collection, laid out like the case indices')
    ap.add_argument('--papers',type=Path,help='Optional local PDF folder')
    ap.add_argument('--out',type=Path,help='Private builds must use a separate destination outside the skill')
    args=ap.parse_args()
    out=(args.out or DEFAULT).resolve()
    if out.suffix.lower()!='.html':
        ap.error('Use an HTML file for --out')
    for path in (args.library,args.papers):
        if path and not path.is_dir():
            ap.error('Missing directory '+str(path))
    in_repo=(HOME.parent/'examples'/'check.py').is_file() and out.is_relative_to(HOME.parent)
    if (args.library or args.papers) and (out.is_relative_to(HOME) or in_repo or not args.out):
        ap.error('Keep the bundled atlas portable. Supply --out outside the skill for local links.')
    rows=catalog(out,args.library.resolve() if args.library else None,
                 args.papers.resolve() if args.papers else None)
    packaged=out in (DEFAULT,LEGACY)
    try:
        if packaged and args.check:
            verify_package(rows)
        else:
            publish_file(DEFAULT if packaged else out,render_atlas(rows),args.check)
            if packaged:
                publish_file(LEGACY,redirect().encode('utf8'),False)
    except (OSError,ValueError) as exc:
        ap.error(str(exc))
    print(DEFAULT.name if packaged else out.name,len(rows),'cases,',
          sum('src' not in r for r in rows),'embedded previews,',
          sum('src' in r for r in rows),'local images,',
          sum('本地 PDF' in r['links'] for r in rows),'local papers,',
          sum(any(k in r['links'] for k in ('DOI','arXiv','NeurIPS')) for r in rows),'linked records')

if __name__=='__main__':
    main()
