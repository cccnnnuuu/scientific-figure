"""Offline, explainable style measurements for imported paper figures.

Captions supply tentative subject labels. Geometry and colour are measured on
the PNG, independent of those labels. No model training or network requests.
"""
from io import BytesIO
import re
import unicodedata

import numpy as np
from PIL import Image


# Keep the seven names in sync with references/{cases,architecture_cases}.json.
CATEGORIES = (
    '待核对', '真实地理栅格及多时相堆叠图', '时间序列与多变量热力图', '二维、三维滑动窗口',
    '神经网络模块与注意力结构', '散点图及评价指标', '统一的科研配色和排版规则', '模型架构与模块设计',
)

_TAGS = {
    '地图': r'地图|研究区|地理分布|空间(?:分布|变化|格局|格网|分异|图)|区位图|栅格|格网|时空网格|格点分布|影像底图|'
           r'\b(?:study (?:area|region|site)|locations? of [\w ]{0,40}(?:sites?|stations?|data sources?)|'
           r'spatial (?:distribution|patterns?|variability|variation|trends?|maps?)|'
           r'(?:location|regional|global|geographic|topographic|land cover) maps?|'
           r'(?<!feature )(?<!attention )(?<!activation )(?<!heat )maps? of (?!features?|attention|activation|correlations?))',
    '站点': r'测站|监测井|站点|\b(?:gauges?|monitoring wells?|stations?)\b',
    '时间序列': r'时间序列|时序|逐(?:月|年|日)|年际变化|随时间|时间变化|月(?:度|尺度)|长序列|'
              r'\b(?:time series|timeseries|temporal (?:changes?|variations?|evolution|profiles?)|annual cycle|'
              r'(?:future|historical|lookback|observed|forecast|predicted|several|multiple) series)\b',
    '预测结果': r'预测(?:结果|曲线|与观测)|\b(?:(?:prediction|forecast(?:ing)?) (?:results?|examples?|plots?)|'
              r'input \d+ (?:predict|forecast) \d+ results?)\b',
    '曲线': r'折线|曲线|\b(?:curves?|line (?:graphs?|plots?|charts?)|predicted [a-z ]{0,36}lines)\b',
    '热图': r'热(?:力|度)?图|相关(?:系数)?矩阵|\b(?:heat ?maps?|correlation matri(?:x|ces))\b',
    '相关性': r'相关(?:性|系数|矩阵)|\b(?:pearson|spearman|correlations?)\b',
    '网格与窗口': r'滑(?:动|移)窗口|移动窗口|滑窗|时空窗口|\b(?:sliding|moving|rolling|spatiotemporal) windows?\b',
    '处理流程': r'流程|技术路线|处理步骤|工作流|\b(?:flow ?charts?|work ?flows?|flow diagrams?|processing pipelines?|flow sheets?)\b',
    '模型结构': r'架构|网络结构|模型结构|网络框架|模型框架|编码器|解码器|编解码|注意力(?:模块|机制)|'
             r'\b(?:architectures?|network structure|model structure|encoder|decoder|attention (?:modules?|mechanism)|'
             r'(?:structure|overview|diagram) of (?:the )?(?:proposed |our )?(?:model|network)|'
             r'(?:network|model|overall|proposed) framework)\b',
    '注意力': r'注意力|\battention\b',
    '卷积': r'卷积|\b(?:cnn|conv[123]d|convolution(?:al)?)\b',
    '残差连接': r'残差(?:连接|块|单元)|\bresidual (?:connections?|blocks?)\b',
    '跳跃连接': r'跳(?:连|跃连接)|\bskip connections?\b',
    '特征融合': r'特征融合|\bfeature fusion\b',
    '双分支': r'双分支|双流|\b(?:two|dual) (?:branch|stream)\b',
    '序列分块': r'序列分块|分块嵌入|\bpatch embedding\b',
    '变量嵌入': r'变量(?:令牌|嵌入)|\b(?:variable tokens?|variable embedding)\b',
    '令牌化': r'令牌化|标记化|\btokeni[sz]ations?\b',
    '自注意力': r'自注意力|\bself attention\b',
    '交叉注意力': r'交叉注意力|\bcross attention\b',
    '散点': r'散点|密度散布|\bscatter(?: ?plots?| ?grams?| diagrams?|ing plots?)?\b|'
           r'\bobserved\b.{0,60}\b(?:against|vs\.?|versus) predicted\b.{0,95}\bdots?\b',
    '柱形与误差': r'柱状|柱形|条形图|误差棒|\b(?:bar (?:charts?|plots?|graphs?)|error bars?)\b',
    '分布': r'箱[形线]|小提琴图|直方图|概率密度|\b(?:box ?plots?|box and whisker|violin plots?|histograms?|probability density)\b',
    '综合评价': r'性能(?:对比|分析|评估|评价|比较|变化)|评价指标|混淆矩阵|消融实验|泰勒图|雷达图|气泡图|线性拟合|'
             r'泛化(?:性能|能力)|敏感性|计算效率|\b(?:performance|efficiency comparison|generalization|sensitivity|'
             r'ablation (?:study|experiments?)|confusion matrix|roc curves?|taylor diagrams?|rmse|mae|f1 score)\b',
    '不确定性': r'不确定性|置信(?:区间|带)|\b(?:uncertainty|confidence intervals?|prediction intervals?)\b',
    '配色与排版': r'配色|色板|排版|版式|\b(?:color|colour) (?:palettes?|schemes?)\b',
    '局部放大': r'局部放大|放大图|\binsets?\b|zoom(?:ed)? in',
    '边缘统计': r'边缘统计|边缘分布|\bmarginal (?:distributions?|histograms?|plots?)',
    '中心环绕': r'环绕式|周围环绕|\bsurrounded by\b',
}
_MODELS = re.compile(
    r'(?<![a-z0-9])(?:iTransformer|Transformer|TimeXer|Autoformer|Informer|PatchTST|'
    r'U ?Net|ViT|ResNet\d*|ConvLSTM|BiLSTM|LSTM|GRU|CNN|MLP|Mamba|Swin)(?![a-z0-9])', re.I)
_DOMAINS = {
    '视觉与语言': r'图文|视觉语言|vision language|image text',
    '光谱建模': r'高光谱|光谱建模|hyperspectral|spectral modeling',
    '多源与双时相': r'多模态|双时相|多源|multimodal|multi modal|bi ?temporal|multi source',
    '时空建模': r'时空|spatio ?temporal',
    '时间序列': _TAGS['时间序列'],
    '视觉骨干与重建': r'图像重建|视觉骨干|image reconstruction|visual backbone',
}


def _text(value):
    value = unicodedata.normalize('NFKC', str(value or '')[:4096])
    value = re.sub(r'(?<=[a-z])[-‐]\s+(?=[a-z])', '', value)
    return re.sub(r'[\s_\-‐‑–—]+', ' ', value).strip()


def _classify(caption, title):
    """Do not classify an arbitrary result plot from the paper title alone."""
    text, title = _text(caption), _text(title)
    hits = {k: m for k, pattern in _TAGS.items() if (m := re.search(pattern, text, re.I))}
    check = []
    if '中心环绕' in hits:
        cat = 6
    elif '网格与窗口' in hits and not {'散点', '热图', '综合评价'} & hits.keys():
        cat = 3
    elif '处理流程' in hits:
        cat = 4
    elif '散点' in hits or '分布' in hits:
        cat = 5
    elif '地图' in hits:
        cat = 1
    elif '热图' in hits or ('相关性' in hits and '时间序列' in hits):
        cat = 2
    elif '综合评价' in hits or '柱形与误差' in hits:
        cat = 5
    elif '预测结果' in hits or '曲线' in hits:
        cat = 2 if '时间序列' in hits or '预测结果' in hits else 5
    elif hits.keys() & {'模型结构', '残差连接', '跳跃连接', '双分支', '特征融合', '变量嵌入',
                        '令牌化', '序列分块', '自注意力', '交叉注意力'}:
        cat = 7
    elif '时间序列' in hits or '相关性' in hits:
        cat = 2
    elif '配色与排版' in hits:
        cat = 6
    elif '注意力' in hits or '卷积' in hits:
        cat = 4
        check.append('出现模块关键词，需判断图中展示的是模型结构还是输出结果。')
    elif '边缘统计' in hits or '局部放大' in hits:
        cat = 6
    else:
        cat = 0
        check.append('图注未提供明确图类，请查看原图后补分类。')
    fields = {}
    tags = list(hits)
    # A curve can mention a decoder without being an architecture diagram.
    # This tag also controls the architecture-specific prompt in the atlas.
    if cat not in (4, 7) and '模型结构' in tags:
        tags.remove('模型结构')
    if cat == 7:
        roles = [('方法对照', r'对比|比较|\b(?:comparison|versus)\b'),
                 ('训练机制', r'训练|损失函数|\b(?:training|loss function)\b'),
                 ('核心模块', r'模块|单元|子网络|\b(?:module|block|unit|subnetwork)\b'),
                 ('总架构', r'整体|总体|总览|模型架构|\b(?:overall|overview|full|entire|architecture)\b')]
        role = next((key for key, pat in roles if re.search(pat, text, re.I)), '待核对')
        domain = next((key for key, pat in _DOMAINS.items() if re.search(pat, text+' '+title, re.I)), '待核对')
        # A named component might not be the model. Keep multiple hits ambiguous.
        names = list(dict.fromkeys(_MODELS.findall(text)))
        model = names[0] if len(names) == 1 else '待核对'
        fields.update(role=role, model=model, domain=domain)
        if '模型结构' not in tags:
            tags.insert(0, '模型结构')
        for k in (role, domain, *names):
            if k != '待核对' and k not in tags:
                tags.append(k)
        check.append('架构方向参考图注和题名。核对模型名、模块层级和真实连接。')
    evidence = [f'图注“{match[0]}”对应{tag}' for tag, match in hits.items()]
    if len(set(hits) & {'地图', '热图', '散点', '时间序列', '处理流程', '模型结构', '曲线', '综合评价', '预测结果'}) > 1:
        check.append('图注包含多种表达，请复核主类别。')
    level = '低' if not cat else ('一般' if check else '较高')
    return dict(category=CATEGORIES[cat], category_id=cat, tags=tags, **fields), evidence, check, level


def _pixels(png):
    # Nearest-neighbour sampling retains source colours. Alpha is viewed on white.
    with Image.open(BytesIO(png), formats=['PNG']) as src:
        w, h = src.size
        if w*h > 48_000_000:
            raise ValueError('Figure exceeds 48 megapixels. Reduce the PDF rendering DPI.')
        data = src.resize((min(640, w), min(640, h)), Image.Resampling.NEAREST)
        rgba = np.asarray(data.convert('RGBA'), dtype=np.int32)
    return w, h, 255 - ((255 - rgba[:, :, :3]) * rgba[:, :, 3:] + 127) // 255


def _palette(rgb):
    """Report the share of *all* sampled pixels in each retained colour cluster."""
    lo, hi = rgb.min(axis=2), rgb.max(axis=2)
    chromatic = (hi >= 64) & (hi - lo >= 30)
    samples = rgb[chromatic]
    total = lo.size
    palette = []
    if len(samples):
        # Aggregate to at most 4096 cells, then coalesce near neighbours. A
        # cell is consumed only once, so the area percentages never double-count.
        cells = (samples // 16) @ np.array([256, 16, 1], dtype=np.int32)
        counts = np.bincount(cells)
        sums = np.stack([np.bincount(cells, weights=v) for v in samples.T], axis=1)
        means = sums[counts > 0] / counts[counts > 0, None]
        counts = counts[counts > 0]
        for _ in range(5):
            seed = means[counts.argmax()]
            cluster = ((means - seed)**2).sum(axis=1) < 42**2
            size = int(counts[cluster].sum())
            if size < max(3, len(samples) * .004):
                break
            color = np.average(means[cluster], axis=0, weights=counts[cluster]).round().astype(int)
            palette.append(dict(hex='#%02X%02X%02X' % tuple(color), pct=round(size*100/total, 4)))
            counts[cluster] = 0
    palette.sort(key=lambda item: -item['pct'])
    return palette, round(100*len(samples)/total, 2), round(100*int((lo >= 245).sum())/total, 2)


def _bands(profile):
    """Find continuous whitespace gutters without treating outer margins as gaps."""
    size = len(profile)
    # Tolerate small interruptions such as a connector across a pale gutter.
    limit = min(.022, max(.004, float(np.quantile(profile, .8))*.07))
    active = np.flatnonzero(profile > limit)
    if not len(active):
        return [], []
    # Only keep separators which leave plausible content on both sides.
    start, stop = int(active[0]), int(active[-1])+1
    bands, gaps = [], []
    for k in np.flatnonzero(np.diff(active) > max(2, size*.012)):
        a, b = int(active[k])+1, int(active[k+1])
        if min(a-start, stop-b) < size*.09:
            continue
        if min(profile[start:a].sum(), profile[b:stop].sum()) < .045*profile.sum():
            continue
        bands.append((start, a))
        gaps.append(round(100*(b-a)/size, 2))
        start = b
    bands.append((start, stop))
    return bands, gaps


def _geometry(rgb):
    edge = np.vstack((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
    base = np.median(edge, axis=0).astype(int)
    if np.mean(np.abs(edge-base).max(axis=1) <= 18) < .65:
        base = np.array([255, 255, 255])
    mask = np.abs(rgb-base).max(axis=2) > 20
    xs, xgaps = _bands(mask.mean(axis=0))
    ys, ygaps = _bands(mask.mean(axis=1))
    populated = sum(int(mask[y0:y1, x0:x1].mean() > .004)
                    for y0, y1 in ys for x0, x1 in xs)
    return dict(columns=len(xs), rows=len(ys), panel_estimate=populated,
                x_gaps_pct=xgaps, y_gaps_pct=ygaps)


def _layout(cat, tags, geom):
    r, c = geom['rows'], geom['columns']
    if '中心环绕' in tags:
        return '中心环绕', '中心留给主图，外围图与对应区域使用相同编号。'
    if '局部放大' in tags:
        return '局部放大', '放大窗标清对应位置和倍率，避免遮挡主图。'
    if '边缘统计' in tags:
        return '边缘统计', '边缘统计与主图对应坐标严格对齐。'
    if '处理流程' in tags:
        return ('分区流程' if r > 1 or c > 1 else '线性流程'), '用统一线型连接主步骤，分清数据流与说明线。'
    if cat == 7:
        if '双分支' in tags or '特征融合' in tags:
            return '分支汇合', '对齐并行分支，在汇合处注明运算和尺寸。'
        if '方法对照' in tags:
            return '并列对照', '各方法按相同阶段对齐，突出改动的模块。'
        return '主干详解', '主干保留输入输出尺寸，局部算子另作放大。'
    if r > 1 and c > 1:
        return '分面矩阵', '按行列分配比较条件，统一同类量的标尺。'
    if r > 1 and '时间序列' in tags:
        return '共轴分轨', '各行对齐时间刻度并明确缺测区间。'
    if max(r, c) > 1:
        return '并列对照', '按比较顺序对齐各幅图的绘图区和图例。'
    return '单幅聚焦', '主图保留足够面积，图例放在不遮挡信息的位置。'


def analyze(png: bytes, caption: str = '', title: str = '') -> dict:
    """Return JSON-safe atlas fields and transparent measurement diagnostics."""
    w, h, rgb = _pixels(png)
    data, evidence, review, level = _classify(caption, title)
    palette, chrom, white = _palette(rgb)
    geom = _geometry(rgb)
    layout, tip = _layout(data['category_id'], data['tags'], geom)
    r, c, n = geom['rows'], geom['columns'], geom['panel_estimate']
    if not n:
        review.append('未分辨出稳定的前景区域，请核对裁切。')
        level = '低'
        structure = '未检出稳定的分隔'
    elif n == 1:
        structure = '未检出明显的贯通分隔'
    else:
        structure = f'留白投影估计 {r} 行 × {c} 列，共 {n} 个图块'
        review.append('文字、坐标轴和色条可能影响图块估计，请核对实际分面。')
    evidence.extend([structure, f'有彩像素约占 {chrom:g}%，近白像素约占 {white:g}%。'])
    if not palette:
        tone = '未提取到稳定彩色，建议用明度和线型区分。'
    elif '地图' in data['tags'] or '热图' in data['tags']:
        tone = '同量纲比较共用色标，按原图图例核对颜色顺序。'
    elif chrom <= 12:
        tone = '保留中性底色，用少量彩色突出重点。'
    else:
        tone = '让同类元素保持同色，重点用对比色区分。'
    note = f'宽高比约 {w/h:.2f}，{structure}。{tip}有彩像素约占 {chrom:g}%。{tone}'
    style = dict(**geom, palette=palette, evidence=evidence, review=review, confidence=level)
    return dict(**data, layout=layout, note=note, colors=[p['hex'] for p in palette],
                width=w, height=h, ratio=round(w/h, 7), near_white_pct=white,
                chromatic_pct=chrom, style=style)
