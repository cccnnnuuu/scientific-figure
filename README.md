# scientific-figure 科研绘图

用 Codex 把研究方法、模型代码和结果数据画成技术路线图、模型架构图和专题地图。可在 **PowerPoint、WPS 演示、draw.io 和 SVG 编辑器**中继续修改，并保留矢量 PDF、PNG 预览和重绘源码。

[**科研图件选型图谱**](scientific-figure/科研绘图案例.html) · [自建图库](#导入自己的论文) · [绘图案例](#绘图案例) · [安装技能](#在自己的项目安装) · [用合成数据试绘](#用合成数据试绘) · [PPT 原生图表](scientific-figure/references/native_charts.md) · [复现论文图件](#把论文图件转为可编辑对象)

## 科研图件选型图谱

**下载后双击 [scientific-figure/科研绘图案例.html](scientific-figure/科研绘图案例.html)，即可离线浏览 1137 幅论文整图预览。** 无需 Python、论文 PDF 或额外的图片文件夹。在 GitHub 上请先下载并解压仓库，或用 Git 克隆到本地，再用浏览器打开这个约 94.0 MiB 的文件。

图谱包含 1001 幅通用绘图案例、136 幅模型架构案例和 36 条局部笔记。试搜 `07-086` 查看模型架构，或搜 `05-25` 查看地图与分布图的组合。选 1–3 幅图，可以比较版式、提取配色并生成绘图提示词。

单文件内嵌 WebP 预览，最长边不超过 1350 像素。[来源与使用范围](SOURCES.md)记录了论文来源和预览图的使用注意事项。原始分辨率 PNG、PDF 和个人图库单独保存在本机。[如何关联已有的原始 PNG](scientific-figure/references/paper_library.md)

[![科研选型图谱的全部整图页面，展示 1137 幅整图的分类、筛选栏和前三张案例预览](examples/atlas.png)](scientific-figure/科研绘图案例.html)

[查看选图与提示词操作步骤](#从选图到绘图)

## 导入自己的论文

在仓库根目录安装依赖并启动本机导入页。

```powershell
python -m pip install -r requirements.txt
python scientific-figure/scripts/paper_library.py serve
```

点“导入论文 PDF”，拖入多份论文。程序按图注和版面提取候选整图，保留图号、页码、图注和裁切范围，识别图类、估计行列并采样配色。点“我的图库”可查找新图、比较版式、确认或修正分类。个人图和 1137 幅内置案例可以一起选取。结果保存在用户主目录的 `scientific-figure-library`，下次可直接打开里面的 HTML。

也可以直接向 Codex 提供 PDF 文件夹。

> 使用 $scientific-figure，把这个文件夹的论文导入我的自建图库，筛选模型架构图和多期空间分布图。按版式和配色整理候选案例，核对整图裁切和图注，保留需要我复核的项目。

自动分析使用图注规则与像素测量。扫描件、跨页图和复杂双栏可能需要人工核对。[查看批量导入、检索、校正和整图库迁移方法](scientific-figure/references/paper_library.md)。

## 绘图案例

以下三张图展示模型架构、空间分布和英文论文排版。点击图片可查看原尺寸 PNG。

### 01　iTransformer-DSF 模型架构

从正下方的 24 个月、13 个变量沿主干向上读。两侧放大嵌入、注意力、前馈和归一化操作。顶部用三种颜色标明动态变量、土壤剖面和时空特征如何拼接成 1,143 维向量。

[![iTransformer-DSF 编码器、土壤卷积分支、时空分支与特征融合](examples/showcase/itransformer-dsf.png)](examples/showcase/itransformer-dsf.png)

### 02　两期空间分布与长期趋势

京津冀平原地下水储量异常（GWSA）在 2005 年 12 月与 2020 年 12 月的两幅地图共用一条色标，单位为 mm。右图展示 2003–2023 年的线性趋势，使用独立色标，单位为 mm/年。

[![京津冀平原两期地下水储量异常分布及 2003–2023 年线性趋势](examples/showcase/gwsa-maps.png)](examples/showcase/gwsa-maps.png)

### 03　论文中的方法与评价

英文版按数据来源、预处理、模型和评价分成四个横区。右侧展开单层编码器的残差连接和跨变量注意力，底部区分粗格网拟合、跨尺度一致性与监测井验证。此图用于演示 JoH 版式，投稿前仍需复核期刊要求。

[![四区英文方法图，包含 iTransformer-DSF 的残差注意力细节、空间校正和三类评价](examples/showcase/gwsa-workflow.png)](examples/showcase/gwsa-workflow.png)

三张图仅提供成图预览，研究数据、模型权重和可编辑原稿保留在作者本地。想自己改图，可从下方的[合成示例](#用合成数据试绘)开始。详见[来源与使用范围](SOURCES.md)。

## 从选图到绘图

1. 搜索编号或关键词，例如 `07-086`、`多源融合`、`01-25`。1137 条整图索引包括 1001 条通用案例和 136 条模型架构案例，覆盖 14 种版式。从“案例范围”选择“本次新增 (797)”可单独浏览补录图件。36 条局部笔记归入相应整图，搜 `03-05` 会找到 `04-01` 整图里的三维窗口笔记。
2. 点开整图，查看画法、刊源、图号和采样色。点击“放大预览”查看细节，需要核对标注时通过来源链接查看论文。页脚另有架构组件工具。
3. 选 1–3 幅对照，分别指定构图、数据表达、配色、模块接口等参考重点。需要投稿时，选择 JoH、JoH:RS、ESSD、RS 或 HESS。复制生成的提示词，在 Codex 里补充自己的研究问题与材料。
4. 用实际数据和模型确认图中内容，逐项核对数字、箭头、单位和可编辑范围。期刊预检结果只覆盖可测项目，规范更新和科学内容仍需人工复核。

## 在自己的项目安装

使用 Python 3.10 或更高版本。建议使用独立虚拟环境。请先准备覆盖中英文和数学符号的 TrueType 字体。Windows 默认查找微软雅黑、Arial 和 Times New Roman。其他系统或缺少这些字体时，将以下路径改成本机实际文件路径，在运行检查前设置常规与粗体字体。

PowerShell

```powershell
$env:FLOW_FONT = "path/to/regular.ttf"
$env:FLOW_FONT_BOLD = "path/to/bold.ttf"
```

macOS 或 Linux 终端

```sh
export FLOW_FONT="path/to/regular.ttf"
export FLOW_FONT_BOLD="path/to/bold.ttf"
```

安装依赖后，可以用[中英文混排示例](examples/mixed_text.json)先测两种字重、中文和 ≥、≤、°、²。以下命令只做预检，遇到越界或字体问题会返回非零状态码。

```sh
python scientific-figure/scripts/render.py examples/mixed_text.json --check-only --strict
```

普通导出默认提示文字越界并保留原布局，正式出图可加 `--strict`。使用 TTC 字体集合时支持分别指定 `FLOW_FONT_INDEX` 和 `FLOW_FONT_BOLD_INDEX`。遇到 CFF 轮廓或缺少字形，见[字体配置与排查](scientific-figure/references/flow.md)。

在下载的仓库根目录运行以下命令。最后一行的路径请换成已有的项目目录。

```powershell
python -m pip install -r requirements.txt
python examples/check.py
python install.py --project "../my-research-project"
```

安装脚本仅复制到指定项目的 `.agents/skills/scientific-figure`。目标已存在时会停止，不覆盖旧版。也可以手动复制整个 [scientific-figure](scientific-figure/) 文件夹到目标项目的 `.agents/skills/`。在 Codex 中打开该项目，可按下列方式调用技能。

> 请使用 $scientific-figure，参考 07-086 的变量令牌和 07-128 的分支对齐，结合我的模型代码和配置绘制架构图。先核对 forward，标明融合位置、真实维度、共享权重和训练专用操作。请输出可编辑图件与重绘源码。

> 请使用 $scientific-figure，参考 01-25 的分区构图，根据我的方法描述和结果表绘制技术路线。用相同单位和色标比较降尺度前后的栅格，按 HESS 的正文图件配置预检。

Codex 负责理解研究材料、确定构图和生成脚本。渲染器读取布局 JSON。绘制真实地图或重跑模型还需相应的数据处理和模型环境。

## 在 PPT 里改数据

时间序列、XY 散点、按频数着色的散点和分组柱形图可用 PowerPoint 或 WPS 演示的“编辑数据”修改。每个图表内嵌独立工作簿，现有数据范围内的改动会更新当前图表。发送 PPTX 时，收件人也能看见表中的数值。其他格式和外部 CSV 独立保存。

从仓库根目录试绘 [合成数据案例](scientific-figure/assets/native_charts.json)，在第一幅图中把 `Data!B7` 改为 5，按回车并等待曲线和高亮点更新。

```powershell
python scientific-figure/scripts/render.py scientific-figure/assets/native_charts.json --strict --out out-native
```

要粘进已有文稿，在命令末尾加 `--pptx-like "组会汇报.pptx"`。脚本只提取目标页尺寸，按比例预先调整图形、线宽和字号。粘贴时选“保留源格式”，保持原尺寸。详见 [原生图表、工作簿字段与缩放](scientific-figure/references/native_charts.md)。

## 自动绘制模型架构图

按实际前向顺序记录分支、张量维度和输出。Python 负责校验维度、选择表示方式、比较三类构图并检查字体、交叠和箭头。可以在仓库根目录直接运行双分支教学示例。

```powershell
python scientific-figure/scripts/draw_architecture.py examples/model_spec.json --preview-all --journal JoH --out out-architecture
```

打开 `out-architecture/architecture.png` 查看选中方案，其他候选在 `source/candidates/`。同目录保留可编辑 PPTX、draw.io、SVG、矢量 PDF 及视觉检查结果。未提供张量时图中会标明示意。参见 [自动布局与适用范围](scientific-figure/references/layout_rules.md)、[模型描述](scientific-figure/references/model_spec.md) 和 [检查已有布局](scientific-figure/references/visual_quality.md)。

## 地理空间科研绘图

地图模块内含 plot-function 0.5.0 和本项目的边界裁剪、按面积统计、矢量导出功能。绘制普通流程图或架构图无需额外的 GIS 依赖。以下命令从仓库根目录运行。

```powershell
python -m pip install -r scientific-figure/scripts/geospatial/requirements.txt
python scientific-figure/scripts/geomap.py --demo --journal HESS --out out-map-demo
```

[查看合成流域、两种网格与边缘统计的试绘效果](examples/geo.png)

> 请使用 $scientific-figure 的地理空间模块，检查我的原始 NetCDF、降尺度 GeoTIFF 和流域 SHP，选取同一有效月份。保留原生分辨率，统一色标，按相交面积绘制经纬度带均值与空间标准差。给出可编辑图、统计表和重绘源码。

查看 [数据格式和配置样例](scientific-figure/references/geospatial.md)。示例用虚构区域和合成数据，缺测标灰，白色为边界外或被剔除的孔洞。用 `python examples/check.py --geo --journals` 验证原有功能、地图导出和独立重绘。

## 把论文图件转为可编辑对象

> 请使用 $scientific-figure 复现这张论文流程图，保留文字、公式、箭头方向与配色。把三维网格重绘为矢量对象，数据图缺原表时单独说明。交付可编辑文件和原图对照页。

可提供截图或指定 PDF 页和图号。内置的 [论文图件复现模块](scientific-figure/references/reproduction.md) 测量图形，Codex 结合原图核对文字、连接关系和公式，再导出并比对。无需安装其他绘图技能。

每张图默认只生成一份 WPS 演示和 PowerPoint 共用的可编辑 PPTX。公式由单层文字和线条组成，可以在组内修改。只有明确需要 PowerPoint 原生公式编辑器时才使用 `--ppt-math office`。多刊适配产生的不同排版合并到同一份 PPTX，页码见 `summary.json` 的 `pptx_slide`。

先运行 [独立合成示例](examples/reproduction_demo.py)。用浏览器打开 `out-repro/review/compare.html`，比较合成参考图与复现稿。用自己的图片时按模块说明运行 `scan` 和 `build`，替换示例中的图形定义。保留原始测量结果和审核后的布局。

```powershell
python examples/reproduction_demo.py --out out-repro
```

## 用合成数据试绘

[查看双分支特征融合的试绘效果](examples/fusion.png)

```powershell
python scientific-figure/scripts/render.py examples/fusion.json --out out-fusion
python examples/check.py --journals
```

打开 `out-fusion` 中的 `flow.pptx`、`flow.drawio`、`flow.svg`、`flow.pdf` 和 `flow.png`。修改 [双分支拼接布局](examples/fusion.json) 再次导出时选择空目录，保留已有手工修改。PPTX、draw.io、SVG 分别编辑。需要自定义模块时，可查阅 [架构组件画法](scientific-figure/references/architecture_components.md)。密集矩阵默认按颜色合成矢量路径，小矩阵可设置 `cells=True` 单格编辑。

PNG 使用 pdftoppm 或 PyMuPDF 生成。字体环境变量影响测量与 PDF 渲染。PPTX、SVG 和 draw.io 仍按布局中的字体名显示，接收电脑也需要相应字体。请在目标软件核对字形、上下标与换行。

## 案例来源与本地原图

- 3 幅合成示例由 [空间与时间图脚本](examples/draw_whole.py) 和 [融合架构布局](examples/fusion.json) 生成。图中数值用于演示，不代表真实研究结果。
- 1137 条整图记录均提供 DOI、arXiv 或会议论文入口，所指版本的页码可能有差异。按文件名统计的 137 份来源可能包含同一论文的不同版本。不同版本和跨类别收录可能指向同一论文或同一插图。
- 需要精读细节时，可用 `--library` 指向按索引整理的原始 PNG 目录。程序按路径和 SHA-256 校验。缺少对应原始 PNG 时，自建图库自动使用随附预览。个人 PDF 和导入图件保存在本机。
- 在浏览器中选图后，将生成的提示词粘贴给 Codex。精确复现时请附原图或本地路径。引用前核对原文，不根据采样色或图像外观推断实验数据、绘图软件或模型行为。
- 项目沿用 research-flowchart 的布局与渲染工作。资料来源和发布范围见 [来源说明](SOURCES.md)。

## 命令与维护

```powershell
python scientific-figure/scripts/cases.py --id 01-25 07-086 --json
python scientific-figure/scripts/cases.py --component attention_map --architecture
python scientific-figure/scripts/publish.py --plan --journal HESS
python scientific-figure/scripts/publish.py examples/fusion.json --journal all --out out-journals
python scientific-figure/scripts/build_atlas.py --check
python examples/check_release.py
```

期刊配置使用 [profiles.json](scientific-figure/journals/profiles.json) 中记录的核查日期。查看各期刊的 `audit.md` 和总表 `summary.json`。默认不生成压缩包或 TIFF。明确需要投稿归档时，`--submission-zip` 仅对有归档配置的期刊生成单图压缩包。

图谱与命令行共用 [通用案例索引](scientific-figure/references/cases.json)、[架构案例索引](scientific-figure/references/architecture_cases.json) 和 [组件推荐规则](scientific-figure/scripts/atlas_index.py)。修改索引、页面模板或合成示例后，运行 `python scientific-figure/scripts/build_atlas.py` 重建 HTML。保留已有的 `科研绘图案例.html` 作为预览图来源。若文件丢失或内嵌图像校验失败，先从完整仓库恢复，再重建。旧入口 `科研图件选型图谱.html` 自动转到含图版。含本地文件链接的版本应使用 `--library`、可选的 `--papers` 和指向仓库外的 `--out` 单独生成。

[技能入口](scientific-figure/SKILL.md) · [组件用法](scientific-figure/references/architecture_components.md) · [结构核验](scientific-figure/references/architecture.md) · [数据图](scientific-figure/references/data.md) · [期刊适配](scientific-figure/references/journals.md) · [布局格式](scientific-figure/references/flow.md)
