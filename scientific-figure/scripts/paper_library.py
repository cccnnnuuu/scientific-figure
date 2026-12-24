"""Build, revise and browse a private PDF figure collection offline."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import sys

from local_collection import (ATLAS, CATEGORIES, atomic, collection_root, editing,
                              save, stock_rows, summarize)


def parse_pages(value):
    if not value:
        return None
    pages=set()
    for term in value.split(','):
        if not re.fullmatch(r'[1-9]\d{0,5}(-[1-9]\d{0,5})?',term):
            raise ValueError('页码从 1 开始，例如 2,4-6')
        nums=list(map(int,term.split('-')))
        if nums[0]>nums[-1] or nums[-1]-nums[0]>5000:
            raise ValueError('页码范围无效')
        pages.update(range(nums[0],nums[-1]+1))
    return sorted(pages)


def clean(text,limit):
    return ' '.join(str(text or '').split())[:limit]


def file_hash(path):
    h=sha256()
    with path.open('rb') as fp:
        for chunk in iter(lambda:fp.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def pdf_files(sources):
    files={}
    for item in sources:
        path=Path(item).expanduser().resolve()
        if path.is_dir():
            for p in sorted(path.rglob('*')):
                if p.suffix.lower()=='.pdf' and p.is_file() and p.resolve().is_relative_to(path):
                    files[p.resolve()]=None
        else:
            files[path]=None
    return list(files)


def restore_missing(root,data,path,digest,pages):
    """Only restore missing PNGs whose re-rendered bytes match the stored digest."""
    from paper_extract import extract_pdf
    missing={}
    for row in data['cases']:
        if row['source_id']!=digest or (pages and row['page'] not in pages):
            continue
        target=root/row['path']
        if not target.exists() and not target.is_symlink():
            missing.setdefault(row['dpi'],{}).setdefault(row['page'],[]).append(row)
    restored=0
    for dpi,group in missing.items():
        for hit in extract_pdf(path,dpi=dpi,pages=sorted(group)):
            image_sha=sha256(hit['png']).hexdigest()
            for row in group[hit['page']]:
                target=root/row['path']
                if image_sha==row['sha256'] and not target.exists():
                    target.parent.mkdir(exist_ok=True)
                    atomic(target,hit['png'])
                    restored+=1
    return restored


def ingest(root,data,path,*,dpi=160,pages=None,display=None):
    import pymupdf
    from paper_extract import extract_pdf
    from paper_style import analyze
    if path.suffix.lower()!='.pdf' or not path.is_file():
        raise ValueError('找不到 PDF 或扩展名不正确')
    digest=file_hash(path)
    docs=data['documents']
    old=docs.get(digest)
    restored=restore_missing(root,data,path,digest,pages) if old else 0
    duplicate=dict(status='duplicate',added=0,restored=restored)
    already=set(old['pages']) if old else set()
    if old and old.get('complete') and pages is None:
        if display is None:
            old['file']=str(path)
        return duplicate
    with pymupdf.open(path) as pdf:
        if not pdf.is_pdf or pdf.needs_pass or pdf.page_count<1:
            raise ValueError('PDF 无效、加密或没有页面')
        title=clean((pdf.metadata or {}).get('title'),200)
        total=pdf.page_count
    if pages and max(pages)>total:
        raise ValueError(f'页码超过本篇的 {total} 页')
    remaining=sorted(set(pages or range(1,total+1))-already)
    if not remaining:
        if old and display is None:
            old['file']=str(path)
        return duplicate
    filename=display or path.name
    doc=dict(old or dict(name=filename,title=title or Path(filename).stem,source_id=digest))
    if display is None:
        doc['file']=str(path)
    prefix=doc.get('prefix','U'+digest[:8].upper())
    if not old and any(d['prefix']==prefix for d in docs.values()):
        prefix='U'+digest[:16].upper()
    figures=root/'figures'
    figures.mkdir(exist_ok=True)
    per_page=Counter()
    rows=[]
    for hit in extract_pdf(path,dpi=dpi,pages=remaining):
        page=int(hit['page'])
        if page not in remaining:
            raise ValueError('提取结果超出所选页')
        per_page[page]+=1
        key=f'{prefix}-{page}-{per_page[page]}'
        png=hit['png']
        caption=clean(hit['caption'],1600)
        fig=clean(hit['figure'],30) or '待核对'
        desc=analyze(png,caption,doc['title'])
        stripped=re.sub(r'^(?:fig(?:ure)?\.?|图)\s*[A-Za-z]?\d+(?:[.-]\d+)*[.：:\s–-]*','',caption,flags=re.I)
        short=re.split(r'(?<=[.。])\s+',stripped)[0][:63].rstrip()
        name=(short+('…' if len(short)<len(stripped) else '')) if short else CATEGORIES[desc['category_id']]+f' · 第 {page} 页'
        rel='figures/'+key+'_full.png'
        target=root/rel
        image_sha=sha256(png).hexdigest()
        if target.exists():
            if target.is_symlink() or file_hash(target)!=image_sha:
                raise ValueError('目标图片已有不同内容，保留原文件 '+rel)
        else:
            atomic(target,png)
        row=dict(desc,id=key,scope='整图',name=name,path=rel,sha256=image_sha,
                 source_id=digest,pdf=doc['name'],paper=doc['title'],journal='自建图库',
                 caption=caption,page=page,fig=fig,method=hit['method'],
                 bbox=[round(float(z),2) for z in hit['bbox']],dpi=hit.get('dpi',dpi),
                 extraction_confidence=round(float(hit['confidence']),3),
                 review=list(hit.get('review',[])),confirmed=False,hidden=False)
        rows.append(row)
    if not rows:
        return dict(status='no_figures',added=0,
                    message='未定位到可靠图件。请核对页码、图注、扫描件或文字层。')
    doc.update(prefix=prefix,pages=sorted(already.union(remaining)),total=total,
               complete=len(already.union(remaining))==total)
    docs[digest]=doc
    data['cases'].extend(rows)
    return dict(status='imported',added=len(rows),restored=restored,ids=[r['id'] for r in rows],
                pages_with_figures=sorted(per_page))


def import_many(root,data,paths,*,dpi=160,pages=None,display=None):
    result=[]
    for path in paths:
        try:
            info=ingest(root,data,path,dpi=dpi,pages=pages,display=display)
        except Exception as exc:
            info=dict(status='error',added=0,message=clean(exc,400))
        result.append(dict(pdf=display or path.name,**info))
    return result


def revise(data,key,*,name=None,category=None,layout=None,tags=None,note=None,confirm=False,hidden=None):
    row=next((r for r in data['cases'] if r['id']==key),None)
    if not row:
        raise ValueError('未找到自建案例 '+key)
    for field,value in [('name',name),('layout',layout),('note',note)]:
        if value is not None:
            if not value.strip():
                raise ValueError('修改内容不能为空 '+field)
            row[field]=clean(value,1200)
    if tags is not None:
        row['tags']=list(dict.fromkeys(t for t in re.split(r'[,，、\s]+',tags) if t))
    if category is not None:
        row['category_id']=category
        from paper_style import CATEGORIES as category_names
        row['category']=category_names[category]
        if category==7:
            for k in ['role','domain','model']:
                row.setdefault(k,'待核对')
        else:
            for k in ['role','domain','model']:
                row.pop(k,None)
    if hidden is not None:
        row['hidden']=bool(hidden)
    if confirm:
        row['confirmed']=True


def main(argv=None):
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser(description=__doc__)
    base=argparse.ArgumentParser(add_help=False)
    base.add_argument('--out',help='Private folder, default ~/scientific-figure-library')
    base.add_argument('--library',help='Optional folder containing the original full-resolution PNGs')
    grp=p.add_subparsers(dest='action',required=True)
    command=grp.add_parser('import',parents=[base],help='Add PDFs or directories recursively')
    command.add_argument('paths',nargs='+')
    command.add_argument('--pages',help='1-based pages, e.g. 3,5-7')
    command.add_argument('--dpi',type=int,default=160,choices=range(72,301),metavar='72..300')
    grp.add_parser('build',parents=[base],help='Rebuild atlas and statistics from existing records')
    server=grp.add_parser('serve',parents=[base],help='Start a loopback-only browser importer')
    server.add_argument('--no-open',action='store_true')
    modify=grp.add_parser('edit',parents=[base],help='Review a private case, keep the PNG')
    modify.add_argument('--id',required=True)
    for key in ['name','layout','tags','note']:
        modify.add_argument('--'+key)
    modify.add_argument('--category',type=int,choices=range(8),help=' / '.join(f'{n} {v}' for n,v in enumerate(CATEGORIES)))
    modify.add_argument('--confirm',action='store_true')
    visible=modify.add_mutually_exclusive_group()
    visible.add_argument('--hide',dest='hidden',action='store_true',default=None)
    visible.add_argument('--show',dest='hidden',action='store_false',default=None)
    args=p.parse_args(argv)
    root=collection_root(args.out)
    try:
        if args.action=='serve':
            from library_server import serve
            serve(root,args.library,not args.no_open)
            return 0
        failed=False
        with editing(root) as data:
            stock=stock_rows(root,data,args.library)
            if args.action=='import':
                paths=pdf_files(args.paths)
                if not paths:
                    raise ValueError('没有找到 PDF 文件')
                result=import_many(root,data,paths,pages=parse_pages(args.pages),dpi=args.dpi)
                atomic(root/'last-import.json',result)
                for item in result:
                    print(item['pdf'],item['status'],item['added'],item.get('message',''),
                          ('已恢复 '+str(item['restored'])+' 幅') if item.get('restored') else '')
                failed=any(t['status'] in ('error','no_figures') for t in result)
            if args.action=='edit':
                revise(data,args.id,name=args.name,category=args.category,layout=args.layout,
                       tags=args.tags,note=args.note,confirm=args.confirm,hidden=args.hidden)
            save(root,data,stock)
            stats=summarize(data)
            linked=sum(bool(r.get('src')) for r in stock)
            print(f"{stats['documents']} PDFs, {stats['visible']} personal figures, "
                  f"{linked} linked originals, {len(stock)-linked} embedded previews")
            print(root/ATLAS)
        return int(failed)
    except (OSError,ValueError,KeyError,ImportError) as exc:
        p.error(str(exc))


if __name__=='__main__':
    raise SystemExit(main())
