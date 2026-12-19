"""Measure delivered files at print size, independently of the drawing code."""
import argparse, json, math, re, sys, zipfile, hashlib
from pathlib import Path
from PIL import Image
from profiles import profile, save_data
try:
    import pymupdf as fitz
except ImportError:
    import fitz

def ext(path):
    s=path.suffix[1:].lower()
    return {'jpeg':'jpg','tiff':'tif'}.get(s,s)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

class Report:
    def __init__(self,p,file):
        self.p=p
        self.record={'journal':p['code'],'stage':p['stage'],'file':file.name,'sha256':sha(file),
                     'profile_date':p['checked'],'measurements':{},'results':[],'review':list(p['review']),
                     'sources':[p['url'],*p['sources']]}
        self.m=self.record['measurements']
    def test(self,title,ok,detail,tier="要求"):
        status='待复核' if ok is None else '通过' if ok else '不符' if tier=='要求' else '提醒'
        self.record['results'].append(dict(item=title,tier=tier,status=status,detail=str(detail)))
    def complete(self):
        a=self.record
        a['summary']={s:sum(r['status']==s for r in a['results']) for s in ['不符','提醒','待复核','通过']}
        a['status']=next((s for s in ['不符','提醒','待复核'] if a['summary'][s]),'已测项通过')
        return a

def bounds(width):
    if not math.isfinite(width) or not 1<=width<=1500:
        raise ValueError("Invalid target width (millimetres)")
    return width

def density(r,kind,actual,px=None):
    p=r.p
    goal=p['dpi'][kind]
    firm=p['publisher']=='Elsevier' and kind in ('line','photo')
    tier="要求" if firm else "出版社建议" if p['publisher']=='Elsevier' else "期刊建议"
    r.test("位图有效分辨率" if px else "矢量文件内置位图",actual+.25>=goal,
           f"{actual:.2f} dpi，{kind} 目标 {goal} dpi",tier)
    if firm and px:
        width=r.m['width_mm']
        for k,w in [('single',90),('full',190)]:
            if abs(width-w)<.1:
                limit=p['minimum_px'][k][kind]
                r.test('像素宽度',px>=limit,f'{px} px，{k} 最低 {limit} px')

def read_bitmap(r,file,width,kind):
    with Image.open(file) as im:
        image_type=im.format
        size=im.size
        meta=im.info.get('dpi',(0,0))
        if isinstance(meta,(float,int)):meta=(meta,meta)
        if image_type=='PNG':
            with file.open('rb') as stream:depth=stream.read(25)[24]
        elif image_type=='TIFF':
            depths=im.tag_v2.get(258,(0,))
            depth=depths[0] if isinstance(depths,tuple) else depths
        else:
            depth=8 if image_type=='JPEG' else None
        rgb=im.mode=='RGB' and depth==8
        one=getattr(im,'n_frames',1)==1
        r.m.update(pixels=list(size),dpi_tag=round(float(meta[0]),2),mode=im.mode,bits=depth)
        r.test('编码和扩展名',{'TIFF':'tif','JPEG':'jpg','PNG':'png'}.get(image_type,'?')==ext(file),image_type)
        r.test('单帧',one,f'{size[0]} × {size[1]} px')
        if r.p.get('rgb8'):
            r.test('RGB 通道',rgb,f'{im.mode} / {depth} bit','期刊建议')
        im.load()
    r.m['width_mm']=width
    r.m['height_mm']=round(width*size[1]/size[0],2)
    effective=size[0]*25.4/width
    r.m['effective_dpi']=round(effective,3)
    density(r,kind,effective,size[0])
    if meta[0] and abs(effective-meta[0])>1:
        r.test('标记与版宽',False,f"文件标记 {float(meta[0]):.1f} dpi。按实际版宽计算有效值。",'项目目标')

def read_pdf(r,file,width,kind,panels,maps,paired=False):
    with fitz.open(file) as doc:
        if not len(doc) or doc.needs_pass:raise ValueError('Empty or protected PDF')
        r.test('单图单页',len(doc)==1,f'{len(doc)} 页，仅检查首页','项目目标')
        pg=doc[0]
        mm=pg.rect.width*25.4/72
        factor=width/mm
        r.m.update(width_mm=width,height_mm=round(pg.rect.height*25.4*factor/72,2),pdf_width_mm=round(mm,2))
        r.test('PDF 物理宽度',abs(width-mm)<.15,f'{mm:.2f} mm，目标 {width:g} mm','项目目标')
        if paired:
            r.test('PNG 与排版源尺寸',abs(pg.rect.height/pg.rect.width-r.m['pixels'][1]/r.m['pixels'][0])*r.m['pixels'][0]<3,
                   '文字指标取自同步生成的 PDF','项目目标')
        images=pg.get_image_info()
        r.m['image_count']=len(images)
        if images:
            def image_dpi(i):
                a,b,c,d,*_=i['transform']
                return min(i['width']*72/max(math.hypot(a,b)*factor,.00001),
                           i['height']*72/max(math.hypot(c,d)*factor,.00001))
            val=min(map(image_dpi,images))
            r.m['min_image_dpi']=round(val,2)
            density(r,kind,val)
        else:
            r.test('矢量内容',True,'无内嵌位图，矢量路径和文字无需 DPI','实测')
        fonts=pg.get_fonts(full=True)
        missing=[f[3] for f in fonts if f[1]=='n/a' or not f[0] or not doc.extract_font(f[0])[3]]
        if fonts:
            r.test('PDF 字体嵌入',not missing,'未嵌入 '+str(missing) if missing else f'{len(fonts)} 种字形资源均已嵌入','项目目标' if paired else '要求')
        spans=[s for b in pg.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']
               for l in b.get('lines',[]) for s in l['spans'] if s['text'].strip()]
        if not spans and not images and not pg.get_drawings():
            r.test('图面内容',False,'未发现文字、路径或图像。')
        if not spans:
            r.test('可测文字',None,'无可提取文字。需核实转曲文字、字号、标注和地图要素。','人工')
            return
        full='\n'.join(s['text'] for s in spans)
        families=sorted({re.sub(r'[-,]?(BoldItalic|Bold|Italic|Regular|Oblique)?(MT)?$','',s['font'].split('+')[-1]) for s in spans})
        r.m.update(font_families=families,text_runs=len(spans))
        if r.p.get('one_family'):
            r.test('统一字体',len(families)==1,', '.join(families),'期刊建议')
        target=r.p['target_pt']
        smallest=min(s['size']*factor for s in spans)
        small=[s['text'] for s in spans if s['size']*factor<target-.02]
        r.m.update(min_pt=round(smallest,3),small_count=len(small))
        r.test('缩印后普通字号',not small,f'{smallest:.2f} pt，目标 {target} pt，低于目标 {len(small)} 处 '+', '.join(small[:4]),'项目目标')
        han=re.findall(r'[\u3400-\u9fff]+',full)
        r.test('英文图中文字初筛',not han,'检测到中文 '+', '.join(han[:3]) if han else '未检出中文。术语需人工审阅。','项目目标')
        bad=[s['text'] for s in spans if not (pg.rect+(-.6,-.6,.6,.6)).contains(fitz.Rect(s['bbox']))]
        r.test('文字页边界',not bad,f'可能越界 {len(bad)} 处 '+', '.join(bad[:4]),'项目目标')
        if panels and r.p.get('brackets'):
            tags=[f'({chr(97+i)})' for i in range(panels)]
            absent=[t for t in tags if t not in full]
            r.test('子图编号',not absent,'缺少 '+', '.join(absent) if absent else ' '.join(tags))
        if maps:
            for name,regex in [('指北文字',r'(?m)^\s*N\s*$'),('比例尺单位',r'\b(?:km|m|mi)\b'),('经度',r'\d°\s*[EW]'),('纬度',r'\d°\s*[NS]')]:
                count=len(re.findall(regex,full))
                r.test('地图初筛 · '+name,True if count>=maps else None,
                       f'{count} 处，预计 {maps} 幅。仅核对文字线索。','辅助检查')
            if r.p.get('coordinate_space'):
                r.test('坐标方向间距',not re.search(r'\d°[EWNS]',full),'方向字母前留空格','期刊指南')
        if '\ufffd' in full:r.test('字体字符',False,'出现替代字符，请核对字形。','项目目标')

def inspect(file,p,width,kind='combination',panels=0,maps=0,pdf_source=None,archive=None,extras=()):
    bounds(width)
    r=Report(p,file)
    r.m.update(kind=kind,bytes=file.stat().st_size)
    fmt=ext(file)
    r.test('图件格式',fmt in p['formats'],f'{fmt.upper()}，{p["stage"]}')
    if maps:
        r.record['review'].append('逐图检查实际指北箭头、比例尺长度、经纬度、投影和 SHP。文字匹配无法验证它们是否正确。')
    if fmt=='pdf':
        read_pdf(r,file,width,kind,panels,maps)
    elif fmt in ('jpg','png','tif'):
        read_bitmap(r,file,width,kind)
        if pdf_source:read_pdf(r,pdf_source,width,kind,panels,maps,True)
        else:r.test('位图文字与布局',None,'单独的位图无法核实字体、字号、子图、文字和地图要素。','人工')
    else:
        r.m.update(width_mm=width)
        r.test('文件解析',None,'仅支持 PDF / PNG / JPG / TIFF 的详细检查。','人工')
    if p.get('min_width'):
        r.test('最小图宽',width>=p['min_width'],f"{width:g} mm，建议 ≥ {p['min_width']} mm",'期刊建议')
    if p.get('preferred_max_mb'):
        size=file.stat().st_size/1e6
        cap=p['preferred_max_mb'].get(fmt,p['preferred_max_mb']['other'])
        r.test('文件大小',size<=cap,f'{size:.3f} MB，建议 ≤ {cap} MB','期刊建议')
    if p['archive'] and archive:
        with zipfile.ZipFile(archive) as z:
            ok=z.testzip() is None and z.namelist()==[file.name] and z.read(file.name)==file.read_bytes()
        r.test('本图 ZIP',ok,'根目录内单图与交付文件逐字节比对')
    elif p['archive']:
        r.record['review'].append('本次只检查单图，未生成或核验投稿 ZIP。请按实际提交阶段复核归档要求。')
    for row in extras:r.test(*row)
    r.record['review'].append('按最终图宽查阅整图，复核线条重叠、色带、科学陈述与来源。图件检查不覆盖整稿或编辑部审核。')
    return r.complete()

def write_report(a,folder):
    save_data(folder/'audit.json',a)
    s=a['summary']
    lines=[f"# {a['journal']} 图件核查", '',f"**{a['status']}**　{a['file']}　{a['stage']}",'',
           '　'.join(f'{k} {v}' for k,v in s.items()),'','| 检查 | 性质 | 结果 | 实测 |','|---|---|---|---|']
    for row in a['results']:
        lines.append('| '+' | '.join(str(row[k]).replace('|','/').replace('\n',' ') for k in ('item','tier','status','detail'))+' |')
    lines+=['','## 仍需复核','',*['- '+x for x in a['review']],'',f"## 官方依据（{a['profile_date']}）",'',
            *[f"- [官方指南 {i}]({url})" for i,url in enumerate(a['sources'],1)]]
    (folder/'audit.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    print(a['journal'],a['file'],a['status'],s,flush=True)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('input',type=Path)
    ap.add_argument('--journal',required=True)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--width-mm',type=float)
    ap.add_argument('--kind',choices=['line','photo','combination'],default='combination')
    ap.add_argument('--maps',type=int,default=0)
    ap.add_argument('--panels',type=int,default=0)
    ap.add_argument('--strict',action='store_true')
    ap.add_argument('--build',action='store_true',help=argparse.SUPPRESS)
    ap.add_argument('--submission-zip',action='store_true',help=argparse.SUPPRESS)
    args=ap.parse_args()
    p=profile(args.journal)
    out=args.out
    width=bounds(args.width_mm if args.width_mm is not None else p['width_mm'])
    if not 0<=args.panels<=26 or args.maps<0:ap.error('Review panel or map count')
    if out.exists() and any(out.iterdir()) and not args.build:ap.error('Use a new output directory')
    out.mkdir(parents=True,exist_ok=True)
    source=archive=None
    file=args.input
    extra=[]
    if args.build:
        cfg=json.loads((out/'build.json').read_text(encoding='utf8'))
        extra=cfg['checks']
        source=file
        dpi=max(p['flat_dpi'],p['dpi'][args.kind])
        candidate=out/(file.stem+'.png')
        if candidate.exists():ap.error("Output already exists")
        with fitz.open(file) as doc:
            page=doc[0]
            if page.rect.width*page.rect.height*(dpi/72)**2>120_000_000:raise ValueError('Review pixel count before rendering')
            page.get_pixmap(dpi=dpi,alpha=False,colorspace=fitz.csRGB).save(str(candidate))
        if p['primary']=='png':file=candidate
        else:
            with Image.open(candidate) as im:
                im.load()
                extra.append(['PNG 附件',im.width*25.4/width+.25>=dpi,
                              f'{im.width} × {im.height} px，{im.width*25.4/width:.1f} dpi，{im.mode}，主文件为 PDF','项目目标'])
        if args.submission_zip and p['archive']:
            archive=out/'figures.zip'
            with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:z.write(file,file.name)
    a=inspect(file,p,width,args.kind,args.panels,args.maps,source,archive,extra)
    write_report(a,out)
    if a['summary']['不符'] or (args.strict and a['status']!='已测项通过'):sys.exit(2)

if __name__=='__main__':
    main()
