# 资料来源与分发范围

## 首页的三张研究案例图

这三幅京津冀平原地下水储量异常（GWSA）空间降尺度图由项目作者提供，按原图展示。它们与下方的合成试绘和论文索引分开存放。

| 图件 | 图中可读的内容 |
| --- | --- |
| [iTransformer-DSF 模型架构](examples/showcase/itransformer-dsf.png) | 变量编码、卷积分支、特征维度和示例位置 |
| [空间分布与趋势](examples/showcase/gwsa-maps.png) | 两期空间分布和多年变化率 |
| [英文方法与评价](examples/showcase/gwsa-workflow.png) | 数据来源、样本数、模型参数和评价设计 |

上述案例仅提供 PNG 预览。原始观测、模型权重、研究区矢量文件和研究工程未随附。安装脚本不复制展示图。图中数据和图件的复用授权请单独向作者确认。合成示例展示绘图方法，无法用来复算上述研究结果。

## 图谱包含什么

自建图库由使用者在本机导入自己的 PDF 后生成。图注、截图、个人笔记、采样结果和 PDF 路径均保留在个人目录。独立的 1137 整图扩展按原始摘要校验，使用相对路径，未随代码仓库分发。仅在有权共享的范围内传递整图目录。参见[个人图库与原图目录](scientific-figure/references/paper_library.md)。

[通用案例](scientific-figure/references/cases.json)和[架构案例](scientific-figure/references/architecture_cases.json)记录出处、图号、页码、构图笔记及原图识别信息。按整图浏览有 1137 条记录，其中 21 条还收有 36 个局部编号的笔记。记录数量按入库案例计算，同一研究的不同版本或多幅图可以分别出现。

每条整图记录都有论文入口，可能指向 DOI、预印本或会议论文页面。图号和页码以实际引用的版本为准。例如可对照 [Remote Sensing 第 15 卷第 3192 号文章](https://www.mdpi.com/2072-4292/15/12/3192)和 [Autoformer 的 NeurIPS 论文页](https://proceedings.neurips.cc/paper_files/paper/2021/hash/bcc0d400288793e8bdcd7c19a8ac0c2b-Abstract.html)。索引提供查找线索，未逐条验证网页可达性或开放获取状态。

- [科研绘图案例.html](scientific-figure/科研绘图案例.html) 内嵌 1137 幅完整构图的压缩预览，由原有整图等比缩放为 WebP，最长边 1350 像素。原始 PNG、局部裁图和论文 PDF 保留在发布目录外。每幅图的详情页可查询来源、图号和页码。
- **预览图及包含这些预览的页面截图需要单独核对分发许可。** 目前尚未逐图核实。项目代码许可不授予第三方插图的使用权。构建脚本校验预览内容和编号，校验通过仅说明文件匹配。
- 借鉴构图时使用自己的研究数据，保留必要引用。复用他人的图像、数据或文字前，按对应材料的具体许可和使用场景核对署名及授权要求。论文链接和图号不代表授权。
- 期刊参数的记录日期和来源见 [期刊配置](scientific-figure/journals/profiles.json)。投稿时以目标期刊当时的作者指南为准。

## 可随示例复算的内容

| 内容 | 重绘入口 | 范围 |
| --- | --- | --- |
| 空间降尺度与剖面对照、时间序列与热图 | [draw_whole.py](examples/draw_whole.py) | 由合成数组生成 field.svg 和 temporal.svg，单位仅供教学 |
| 双分支特征融合 | [fusion.json](examples/fusion.json) 与 [render.py](scientific-figure/scripts/render.py) | 模型示例，未使用实测权重 |
| 架构组件一览 | [architecture_gallery.py](scientific-figure/scripts/architecture_gallery.py) | 可选绘制工具，独立于论文索引 |
| 复现实例 | [reproduction_demo.py](examples/reproduction_demo.py) | 以合成原图检验文字、公式、线条和可编辑输出 |
| atlas.png | [科研绘图案例](scientific-figure/科研绘图案例.html) | 本地图谱的“全部整图”页面截图，显示已关联的 1137 幅论文整图 |

修改前两项示例后，用 [build_atlas.py](scientific-figure/scripts/build_atlas.py) 更新图谱。如需更新截图，请用未载入本地论文或个人数据的分享版。

## 代码与依赖

地理模块内置 Longhao Wang 的 [plot-function 0.5.0](https://github.com/GISWLH/plot-function/tree/c220624ae5d6e178e194d73a550c7dc038f0dc5d/plot_function) Python 源码，保留 [MIT 许可及版权声明](scientific-figure/scripts/geospatial/_vendor/plot_function/LICENSE) 和 [版本记录](scientific-figure/scripts/geospatial/_vendor/NOTICE)。项目另行实现数据读取、裁剪、统计核验和跨格式输出。分发本模块或随图源码时保留该声明。未收入上游论文示例、图片、区域边界和示例气象数据。

地图预览 geo.png 由 [合成数据生成器](scientific-figure/scripts/geospatial/demo.py) 和 [地图命令](scientific-figure/scripts/geomap.py) 输出。虚构流域和两期数值均由脚本生成，不代表实测结论。地图另需安装 [地理依赖](scientific-figure/scripts/geospatial/requirements.txt)。

本项目沿用 research-flowchart 中的布局与渲染工作。论文图件复现模块参考过 [figure-to-pptx 的设计思路](https://github.com/mkiai/ppt_skill)，本仓库提供单独实现，无需安装该项目。发布者应核对沿用代码和案例笔记的来源，按适用条款保留署名与许可说明。

[Python 依赖](requirements.txt)由使用者安装，字体由本机提供。PDF 解析与期刊检查使用 PyMuPDF，其[官方许可说明](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)列出 AGPL 与商业许可两种方式。公开分发或提供在线服务前，应按实际集成方式核对条款。项目许可仅能覆盖发布者有权许可的内容。第三方软件、字体、论文和使用者提供的数据适用各自的许可或授权。有关仓库许可的说明见 [GitHub 文档](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)。
