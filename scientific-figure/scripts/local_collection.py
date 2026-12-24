"""Private atlas data. This module stays usable without graphics dependencies."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import tempfile

from atlas_index import relative_png, suggest, verified_image
from build_atlas import HOME, render_atlas, catalog, local_file

DEFAULT_ROOT = Path.home() / 'scientific-figure-library'
FILENAME = 'library.json'
ATLAS = '科研图件选型图谱.html'
PORTABLE = '科研图件选型图谱_1137整图版'
FORMAT = 'scientific-figure/local-v1'
ID = re.compile(r'U[0-9A-F]{8,16}-[0-9]+-[0-9]+')
CATEGORIES = ('待核对', '地理栅格', '时间序列与热图', '滑动窗口', '网络结构',
              '模型评价', '配色与排版', '模型架构')


def collection_root(value=None):
    return Path(value or os.environ.get('SCIENTIFIC_FIGURE_COLLECTION') or DEFAULT_ROOT).expanduser().resolve()


def find_library(custom=None, data=None, root=None):
    """Prefer an explicit collection, then saved and adjacent original folders."""
    if custom:
        base=Path(custom).expanduser().resolve()
        if not base.is_dir():
            raise ValueError('原图库目录不存在 '+str(base))
        return base
    if data and data.get('library'):
        saved=Path(data['library'])
        if saved.is_dir():
            return saved.resolve()
    parents=[root,root.parent] if root else []
    for base in dict.fromkeys([*parents,Path.cwd(),*Path.cwd().parents,*HOME.parents]):
        for name in ('科研绘图论文案例', PORTABLE, '科研图件选型图谱_340整图版'):
            if (base/name).is_dir():
                return (base/name).resolve()
    return None


def check_root(root):
    # Private files may not replace a checkout, a user's own atlas, or a source directory.
    if any(part in {'.git','.agents','.codex'} for part in root.parts) or root.is_relative_to(HOME) or (
        (HOME.parent/'examples'/'check_release.py').is_file() and root.is_relative_to(HOME.parent)
    ):
        raise ValueError('自建图库必须在技能和候选仓库之外。')
    if root.exists() and not (root/FILENAME).is_file() and (not root.is_dir() or any(root.iterdir())):
        raise ValueError('请选择空目录或已有的自建图库，不能覆盖已有文件。')
    for part in (FILENAME, ATLAS, 'figures', 'statistics.json', 'last-import.json'):
        path=root/part
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('图库路径指向目录外 '+part)


def load(root):
    file=root/FILENAME
    if not file.exists():
        return dict(format=FORMAT,documents={},cases=[])
    data=json.loads(file.read_text(encoding='utf-8-sig'))
    if data.get('format')!=FORMAT or not isinstance(data.get('documents'),dict) or not isinstance(data.get('cases'),list):
        raise ValueError('无法识别的自建图库格式，未写入。')
    ids=set()
    for row in data['cases']:
        key=row['id']
        if not ID.fullmatch(key) or key in ids or row['source_id'] not in data['documents']:
            raise ValueError('自建案例编号重复、格式错误或缺少出处。')
        ids.add(key)
        if relative_png(row)!='figures/'+key+'_full.png' or not re.fullmatch('[0-9a-f]{64}',row['sha256']):
            raise ValueError('自建图片路径或摘要格式不正确 '+key)
        if not all(re.fullmatch('#[a-fA-F0-9]{6}',color) for color in row['colors']):
            raise ValueError('采样色错误 '+key)
        if row['category_id'] not in range(len(CATEGORIES)):
            raise ValueError('分类错误 '+key)
    return data


@contextmanager
def editing(root):
    check_root(root)
    root.mkdir(parents=True,exist_ok=True)
    lock=root/'.import.lock'
    try:
        fp=lock.open('x',encoding='ascii')
    except FileExistsError:
        raise ValueError('此图库正在更新。若之前异常退出，请确认没有写入任务后再移除 .import.lock。') from None
    try:
        with fp:
            fp.write(str(os.getpid()))
        yield load(root)
    finally:
        lock.unlink(missing_ok=True)


def atomic(path, content):
    if not isinstance(content, bytes):
        content=(json.dumps(content,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf8')
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as output:
        temp=Path(output.name)
        try:
            output.write(content)
            output.close()
            temp.replace(path)
        finally:
            output.close()
            temp.unlink(missing_ok=True)


def user_rows(data):
    """Rebuild trusted display fields and links rather than taking HTML from the index."""
    for item in data['cases']:
        if item.get('hidden'):
            continue
        row=dict(item, user=True, details=[], links={}, scope='整图')
        for key in ('src','own','sample','asset','related'):
            row.pop(key,None)
        row['parts']=suggest(row)
        yield row


def summarize(data):
    from collections import Counter
    rows=list(user_rows(data))
    def top(values):
        return dict(Counter(values).most_common())
    return dict(documents=len(data['documents']),visible=len(rows),
                hidden=len(data['cases'])-len(rows),unconfirmed=sum(not r.get('confirmed') for r in rows),
                categories=top(CATEGORIES[r['category_id']] for r in rows),
                layouts=top(r['layout'] for r in rows),tags=top(t for r in rows for t in r['tags']),
                color_figures=top(color for r in rows for color in dict.fromkeys(r['colors'])))


def combined(root, data, stock, *, verify=True):
    target=root/ATLAS
    personal=[]
    for row in user_rows(data):
        if not verify or verified_image(root,row):
            row['src']=local_file(root,row['path'],target)
        doc=data['documents'][row['source_id']]
        path=Path(doc['file']) if doc.get('file') else None
        if path and path.is_absolute() and path.suffix.lower()=='.pdf' and path.is_file():
            row['links']['本地 PDF']=path.as_uri()+'#page='+str(int(row['page']))
        personal.append(row)
    return personal+stock


def save(root,data,stock):
    rows=combined(root,data,stock)
    html=render_atlas(rows)
    atomic(root/FILENAME,data)
    atomic(root/'statistics.json',summarize(data))
    atomic(root/ATLAS,html)
    missing=[row['id'] for row in rows if row.get('user') and not row.get('src')]
    if missing:
        print('图片缺失或摘要不符，保留笔记：'+'、'.join(missing))
    return rows


def stock_rows(root,data,library=None):
    base=find_library(library,data,root)
    if base:
        data['library']=str(base)
    return catalog(root/ATLAS,base)
