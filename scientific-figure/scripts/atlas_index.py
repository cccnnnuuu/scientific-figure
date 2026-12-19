"""Shared, conservative suggestions based on case annotations, not model inference."""
import hashlib
import re
from pathlib import PurePosixPath


def whole_index(records):
    """Attach each panel note to its unique complete figure on the same page."""
    parents={}
    for c in records:
        if c['scope']=='整图':
            key=(c['pdf'],str(c['page']),str(c['fig']).strip())
            parents.setdefault(key,[]).append(c)
    result={}
    for c in records:
        if c['scope']=='整图':
            continue
        number=re.match(r'^\d+',str(c['fig']).strip())
        key=(c['pdf'],str(c['page']),number[0] if number else '')
        choices=parents.get(key,[])
        if c['scope']!='局部图' or len(choices)!=1:
            raise ValueError('Review the parent figure for '+c['id'])
        result[c['id']]=choices[0]['id']
    return result


def whole_cases(records):
    """Panel IDs are searchable annotations, not extra preview cards."""
    family=whole_index(records)
    complete={c['id']:dict(c,details=[]) for c in records if c['scope']=='整图'}
    for c in records:
        if c['id'] in family:
            details=complete[family[c['id']]]['details']
            details.append({k:c[k] for k in ('id','name','fig','note','tags','layout')})
    return list(complete.values())

PARTS = {
    'series': '多变量序列', 'matrix': '矩阵', 'volume': '立体特征块',
    'tokens': '变量令牌', 'vector': '特征向量', 'attention_map': '多头注意力',
    'conv_stack': '一维卷积组', 'mlp': '全连接网络', 'operator': '算子',
    'repeat_block': '重复层', 'residual_add': '残差相加', 'skip': '跳连',
    'fusion': '向量拼接'
}


def suggest(case):
    """Candidate drawing symbols only. Check all operators against the user's model."""
    topic = ' '.join([case['name'], *case['tags'], case['note']])
    network = bool(case.get('role') or case['id'].startswith('04-') or '模型结构' in case['tags'])
    def hit(regex):
        return bool(re.search(regex,topic,re.I))

    chosen = []
    if hit('时间序列|时序|时间步|折线|变量嵌入|历史序列'):
        chosen.append('series')
    if network:
        if hit('令牌|token|变量嵌入|嵌入层|序列分块'):
            chosen.append('tokens')
        if hit('注意力|attention|多头自注意|QKV'):
            chosen.append('attention_map')
        if hit('一维卷积|conv1d|1d.cnn|1维卷积'):
            chosen.append('conv_stack')
        if hit('拼接|串联向量|concat'):
            chosen.append('fusion')
        if hit('残差|加法|相加'):
            chosen.append('residual_add')
        if hit('跳接|旁路|跳跃|短接|残差|跨层|skip'):
            chosen.append('skip')
        if hit('重复|层数|多层|层叠|堆叠|编码层'):
            chosen.append('repeat_block')
        if hit('MLP|回归头|全连接|前馈|感知机'):
            chosen.append('mlp')
        if hit('融合|向量|投影|通道|嵌入'):
            chosen.append('vector')
    if hit('特征块|体素|立方体|三维|栅格堆叠|特征图|卷积|多尺度|叠层'):
        chosen.append('volume')
    if hit('矩阵|热图|网格|棋盘'):
        chosen.append('matrix')
    if network and (not chosen or hit('门控|归一化|运算|激活|损失')):
        chosen.append('operator')
    return chosen


def relative_png(case):
    path = PurePosixPath(str(case['path']).replace('\\','/'))
    if (path.is_absolute() or '..' in path.parts or ':' in str(path)
            or path.suffix.lower()!='.png' or not path.name.startswith(case['id']+'_')):
        raise ValueError('Unsafe or mismatched case image path: '+case['id'])
    return path.as_posix()


def verified_image(root,case):
    if root is None:
        return None
    root=root.resolve()
    image=(root/relative_png(case)).resolve()
    if not image.is_relative_to(root) or not image.is_file():
        return None
    if hashlib.sha256(image.read_bytes()).hexdigest()!=case['sha256']:
        return None
    return image


def paper_links(case):
    """Resolve only identifiers recorded in the metadata. No web requests."""
    links = {}
    doi = case.get('doi','').strip()
    if re.fullmatch(r'10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+',doi):
        links['DOI'] = 'https://doi.org/'+doi
    match = re.fullmatch(r'(\d{4}\.\d{4,5}(?:v\d+)?)\.pdf',case['pdf'],re.I)
    if match:
        links['arXiv'] = 'https://arxiv.org/abs/'+match[1]
    if re.fullmatch(r'\d{4}\.\d{4,5}(?:v\d+)?',case.get('arxiv','')):
        links['arXiv'] = 'https://arxiv.org/abs/'+case['arxiv']
    if re.fullmatch(r'20\d{2}/hash/[a-f0-9]{32}-Abstract\.html',case.get('proceedings','')):
        links['NeurIPS']='https://proceedings.neurips.cc/paper_files/paper/'+case['proceedings']
    return links
