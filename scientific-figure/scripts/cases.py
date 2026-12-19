"""Search captioned cases without scanning large images. Standard library only."""
import argparse, json, re, sys
from pathlib import Path
from collections import Counter
from atlas_index import PARTS, paper_links, suggest, verified_image, whole_cases
from build_atlas import DEFAULT
from profiles import key as journal_key
from local_collection import FILENAME,collection_root,find_library,load,user_rows
HOME=Path(__file__).resolve().parent.parent
LIB=json.loads((HOME/'references'/'cases.json').read_text(encoding='utf8'))['cases']
ARCH=json.loads((HOME/'references'/'architecture_cases.json').read_text(encoding='utf8'))['cases']
LIB=LIB+ARCH
WHOLE=whole_cases(LIB)
PARENTS={d['id']:v for v in WHOLE for d in v['details']}
DOMAINS=sorted({v['domain'] for v in ARCH})
ROLES=sorted({v['role'] for v in ARCH})
LAYOUTS=sorted({v['layout'] for v in LIB})
TAGS=sorted({t for v in LIB for t in v['tags']})
# Related concepts only broaden query matching. Explicit tags and layouts stay strict.
RELATED={
    '井站':('站点','监测井','井位'),'水井':('站点','监测井'),'水位':('地下水','站点'),
    '时序':('时间序列','曲线'),'序列':('时间序列',),'月水位':('地下水','时间序列'),
    'gwsa':('地下水','含水层'),'twsa':('陆地水储量','水储量'),
    '热力图':('热图',),'栅格':('地图','网格与窗口'),'流程图':('处理流程',),
    '模型架构':('模型结构','网络拓扑'),'时序预测':('时间序列','时空预测'),
    '架构图':('总架构','模型结构'),'跳连':('跳跃连接','跨层','跳接'),
    '多模态':('多源融合','双分支','多模态'),'多源融合':('门控融合','双流','多模态'),
    '损失':('损失函数','监督','训练机制'),'外生':('外生变量','静态属性'),
    'token':('令牌','变量嵌入','分块嵌入'),'降尺度':('尺度变换','超分辨率','粗细网格'),'放大图':('局部放大',),'站点':('井位','测站'),
}
def initialize_collection(root):
    global LIB, WHOLE, ARCH, DOMAINS, ROLES, LAYOUTS, TAGS
    data=load(root)
    personal=list(user_rows(data))
    LIB=personal+[c for c in LIB if not c.get('user')]
    WHOLE=whole_cases(LIB)
    ARCH=[v for v in LIB if v.get('role')]
    DOMAINS=sorted({v['domain'] for v in ARCH})
    ROLES=sorted({v['role'] for v in ARCH})
    LAYOUTS=sorted({v['layout'] for v in LIB})
    TAGS=sorted({t for v in LIB for t in v['tags']})
    return data

def source_key(row):
    return row.get('source_id',row['pdf'])

def choose(a):
    if a.id:
        table={v['id']:v for v in LIB}
        if a.scope=='整图':
            table.update({v['id']:v for v in WHOLE})
            table.update(PARENTS)
        unknown=[k for k in a.id if k not in table]
        if unknown:raise SystemExit('Unknown case IDs: '+', '.join(unknown))
        return list({table[k]['id']:table[k] for k in a.id if not a.personal or table[k].get('user')}.values())
    if a.same_paper:
        ref=next((v for v in LIB if v['id']==a.same_paper),None)
        if not ref:raise SystemExit('Unknown case ID: '+a.same_paper)
        return [v for v in (WHOLE if a.scope=='整图' else LIB)
                if (not a.personal or v.get('user')) and source_key(v)==source_key(ref)
                and (a.scope=='全部' or v['scope']==a.scope)]
    words=[x.casefold() for x in re.split(r'[\s,，、。；;：:！？!?]+',a.query.strip()) if x]
    if any(len(t)>6 and re.search(r'[\u4e00-\u9fff]',t) for t in words):
        phrases={term.casefold() for c in ARCH for term in [c['model'],*c['tags'],*c.get('aliases',[])] if len(term)>1}
        hits={term for term in phrases if any(term in w for w in words)}
        words=list(dict.fromkeys(words+sorted(t for t in hits if not any(t!=s and t in s for s in hits))))
    candidates=[]
    for v in (WHOLE if a.scope=='整图' else LIB):
        if a.personal and not v.get('user'):continue
        if a.architecture and not v.get('role'):continue
        if a.role and v.get('role')!=a.role:continue
        if a.domain and v.get('domain')!=a.domain:continue
        if a.model and a.model.casefold() not in v.get('model','').casefold():continue
        if a.scope!='全部' and v['scope']!=a.scope:continue
        if a.layout and v['layout'] not in a.layout:continue
        if v['layout'] in a.avoid:continue
        if a.tag and not set(a.tag).issubset(v['tags']):continue
        if a.journal and journal_key(a.journal)!=journal_key(v['journal']):continue
        if a.component and a.component not in suggest(v):continue
        title=v['name'].casefold()
        body=' '.join([v['layout'],*v['tags'],v['note'],v['pdf'],v.get('paper',''),v.get('caption',''),v.get('doi',''),*v.get('aliases',[])]).casefold()
        for detail in v.get('details',[]):
            body+=' '+' '.join([detail['id'],detail['name'],detail['note'],*detail['tags']]).casefold()
        score=sum(6 if w in title else 4 if w in v['tags'] else 3 if w in body else
                  2 if any(related in title+' '+body for related in RELATED.get(w,())) else 0 for w in words)
        if words and not score:continue
        if words and v.get('model','').casefold() in words:score+=12
        if len(words)>1 and all(w in title+' '+body for w in words):score+=7
        if a.ratio:score+=2*min(v['ratio']/a.ratio,a.ratio/v['ratio'])
        candidates.append((score,v))
    picked=[];papers=set();types=set();figures=set()
    while candidates and len(picked)<a.limit:
        def rating(e):
            value,v=e
            return value+5*(v['layout'] not in types)+2*(v['pdf'] not in papers)
        best=max(candidates,key=rating);candidates.remove(best);v=best[1]
        fig=(source_key(v),v['page'],v['id'] if v.get('user') else re.split(r'[^0-9]+',v['fig'],1)[0] or v['fig'])
        if fig in figures:continue
        picked.append(v);papers.add(v['pdf']);figures.add(fig);types.add(v['layout'])
    return picked
def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    pre=argparse.ArgumentParser(add_help=False)
    pre.add_argument('--collection',help='Private PDF library folder made with paper_library.py')
    pre.add_argument('--personal',action='store_true',help='Limit searches to imported items')
    cfg,_=pre.parse_known_args()
    root=collection_root(cfg.collection)
    if (cfg.collection or cfg.personal) and not (root/FILENAME).is_file():
        pre.error('此目录还没有自建图库，请先导入论文。')
    data=initialize_collection(root)
    p=argparse.ArgumentParser(description=__doc__,parents=[pre])
    p.add_argument('--query','-q',default='',help='space-separated alternatives, ranked by relevance and diversity')
    p.add_argument('--scope',choices=['整图','局部图','全部'],default='整图')
    p.add_argument('--id',nargs='+',help='resolve panel IDs to whole figures by default. Use --scope 局部图 for the original crop')
    # Private tags/layouts can disappear when their only example is hidden.
    p.add_argument('--layout',nargs='+',choices=None if data['cases'] else LAYOUTS)
    p.add_argument('--avoid',nargs='+',choices=None if data['cases'] else LAYOUTS,default=[])
    p.add_argument('--tag',nargs='+',choices=None if data['cases'] else TAGS,help='must include all specified encodings')
    p.add_argument('--journal')
    p.add_argument('--component', choices=sorted(PARTS), help='case annotations suggesting a component')
    p.add_argument('--architecture',action='store_true',help='only the 07 architecture collection')
    p.add_argument('--role',choices=ROLES,help='architecture diagram purpose')
    p.add_argument('--domain',choices=DOMAINS,help='architecture application')
    p.add_argument('--model',help='case-insensitive model name substring')
    p.add_argument('--same-paper',metavar='ID',help='figures in the source PDF with the specified scope, ignoring the limit')
    p.add_argument('--ratio',type=float,help='preferred width / height')
    p.add_argument('--list',action='store_true')
    p.add_argument('--limit',type=int,default=4)
    p.add_argument('--library',help='path to the folder containing the original PNG collection')
    p.add_argument('--json',action='store_true')
    a=p.parse_args()
    if a.limit<1 or (a.ratio is not None and a.ratio<=0):p.error('use positive limit and ratio')
    if a.list:
        arch=[v for v in ARCH if not a.personal or v.get('user')]
        available=[v for v in LIB if not a.personal or v.get('user')]
        print('架构图角色',dict(Counter(v['role'] for v in arch)))
        print('架构方向',dict(Counter(v['domain'] for v in arch)))
        if a.architecture:
            print('架构版式',dict(Counter(v['layout'] for v in arch)))
            print('收录模型',' / '.join(dict.fromkeys(v['model'] for v in arch)))
            return
        print('全部版式  '+' / '.join(sorted({v['layout'] for v in available})))
        print('表达方式  '+' / '.join(sorted({t for v in available for t in v['tags']})))
        print('整图版式  ',dict(Counter(v['layout'] for v in available if v['scope']=='整图')))
        return
    base=Path(a.library).expanduser().resolve() if a.library else find_library(None,data,root)
    found=choose(a)
    for v in found:
        if a.id:
            v['matched_detail_ids']=[c['id'] for c in v.get('details',[]) if c['id'] in a.id]
        f=verified_image(root if v.get('user') else base,v)
        v['file']=str(f) if f else None
        if not v.get('user') and DEFAULT.is_file():
            v['atlas']=DEFAULT.as_uri()+'#'+v['id']
        v['components']=suggest(v)
        v['links']=paper_links(v)
    if a.json:print(json.dumps(found,ensure_ascii=False));return
    if not found:print('无符合条件的记录。试去掉 --query，分别用单个 --tag 检索。多个标签必须同时满足。需要局部图时再用 --scope 全部。')
    for e in found:
        print(e['id'],e['scope'],e['layout'],e['name'],' · '.join(e['tags']))
        print(' ',e['note'])
        for detail in e.get('details',[]):
            print('  局部笔记',detail['id'],detail['name'],detail['note'])
        if e.get('role'):
            print(' ',e['paper'])
            if e.get('related'):print('  相关参考',' '.join(e['related']))
            print('  同篇案例',' '.join(v['id'] for v in ARCH if source_key(v)==source_key(e) and v['id']!=e['id']) or '无')
        print(' ',e['journal'],e['pdf'],'p.',e['page'],'Fig.',e['fig'])
        if e['components']: print('  候选画法',' · '.join(e['components']))
        if e['links']: print('  来源标识',' '.join(e['links'].values()))
        print('  像素色样',' '.join(e['colors']) or '未提取到明显彩色','  宽高比',e['ratio'])
        if e.get('atlas'):print('  整图预览',e['atlas'])
        if e['file']:print('  原始 PNG',e['file'])
        elif not e.get('atlas'):print('  未匹配原图，请核对相对路径和 SHA-256。')
if __name__=='__main__':main()
