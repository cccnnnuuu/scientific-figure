# 流程定义与命令

使用 Python 3.10 以上版本。需要 python-pptx、XlsxWriter、lxml、reportlab、Pillow。PNG 可通过 PATH 中的 pdftoppm 或 PyMuPDF 渲染。Windows 优先采用微软雅黑、Arial 或 Times New Roman。其他环境可设置 FLOW_FONT 和 FLOW_FONT_BOLD 为覆盖所需字符的 TrueType 字体路径。

在技能根目录执行，输入路径可换成任务中 flow.json 的完整路径。导出文件全部以 flow 为文件名，任务目录中应保留 JSON 和图件。不要将导出目录指向已有手改稿的文件夹。

```powershell
python scripts/render.py work/flow.json --out work/draft
python scripts/render.py work/flow.json --theme indigo --out work/indigo
```

## 原生图表和汇报页

用带 `chart` 数据的节点生成原生折线、散点或柱形图。执行 `python scripts/render.py assets/native_charts.json --out work/native --strict` 可试绘三张合成图。准备粘贴到已有汇报时追加 `--pptx-like 汇报.pptx`，或指定 `--pptx-size wide`。两种选项互斥。详见 [字段、工作簿与粘贴测试](native_charts.md)。

## 先核对字体和文字尺寸

在技能目录运行下列命令，只检查输入，不生成图件。第二条在预检通过后才导出。

```sh
python scripts/render.py work/flow.json --check-only --strict
python scripts/render.py work/flow.json --out work/checked --strict
```

- 默认导出前根据 PDF 实际选用的字体逐行测量。超过文本框 1 个画布像素时报告节点 ID、行号、实测宽度、可用宽度和可行的换行位置。保留原文、字号和坐标。高度根据行数和 1.2 倍字号的行距估计。多行建议同时提示需要增加的高度。
- 默认遇到越界给出警告并继续导出。`--strict` 会在写入前停止并返回状态码 2。`--check-only` 单独使用时保留默认警告模式，配合 `--strict` 可用于自动测试。使用 `publish.py --strict` 也会先核查原始布局。
- 例如 22 px Arial 的英文 “Regional flash drought events” 约宽 291 px。原框宽 140 px、高 60 px 时，三行约需 75 px 高。也可以把宽度增至 160 px，保留 60 px 高，在 JSON 中写 `"text":"Regional flash\ndrought events"`，再按实际字体复检。
- 只有确认需要让标签伸出其定位框时，才在该节点中设置 `"allow_text_overflow": true`。这只略过该节点的框内宽高检查，缺字、无效字体、画布和交叠检查不受此项影响。旋转、特殊形状、PPT 和浏览器字体替换的实际效果仍需看图确认。

### 在 Linux 或 macOS 使用字体文件

选择含 TrueType 轮廓和所用字符的字体。把命令中的路径换成实际安装路径。中英文和符号均需字形覆盖，常规和粗体分别配置。

```sh
export FLOW_FONT="/path/to/regular.ttf"
export FLOW_FONT_BOLD="/path/to/bold.ttf"
python scripts/render.py ../examples/mixed_text.json --check-only --strict
```

使用字体集合时可另设 `FLOW_FONT_INDEX` 和 `FLOW_FONT_BOLD_INDEX`，索引从 0 开始，默认均为 0。两个变量分别对应常规和粗体指定的文件。若两种字重来自同一集合，把两个文件变量指向同一路径，再按实际字库设置各自的索引。普通单字体文件使用 0。

文件后缀不能判断轮廓。预检会读取实际选中的字库。CFF 或 CFF2 轮廓无法由当前 ReportLab TrueType 导出器嵌入时，请换用含 `glyf` 轮廓的字体或集合中的兼容字库。对于缺字，按提示的节点、文件和 Unicode 码位检查字形。字体错误在默认和严格模式下都会阻止导出。无需修改字体扩展名。

## 示例

```json
{
  "name":"时序数据预处理", "width":940, "height":240, "font":"Microsoft YaHei", "theme":"lake",
  "nodes":[
    {"id":"obs","kind":"round","x":40,"y":80,"w":220,"h":80,"text":"逐月观测值","fill":"@pale","stroke":"@data","color":"@ink","bold":true},
    {"id":"align","kind":"round","x":360,"y":80,"w":220,"h":80,"text":"按月份对齐","fill":"@mint","stroke":"@model","color":"@ink","bold":true},
    {"id":"series","kind":"round","x":680,"y":80,"w":220,"h":80,"text":"对齐后的序列","fill":"@cream","stroke":"@warm","color":"@ink","bold":true}
  ],
  "edges":[
    {"id":"e1","source":"obs","target":"align","exit":"R","entry":"L","color":"@line"},
    {"id":"e2","source":"align","target":"series","exit":"R","entry":"L","color":"@line"}
  ]
}
```

## 书写要点

- 坐标均为像素，96 px 为 1 英寸。左上为原点。节点顺序从底层到上层，边绘制在顶部。ID 在全文唯一，以英文字母或下划线开头。
- kind 可取 rect、round、ellipse、diamond、text、image。框的 text 可以为空。文字使用 size、bold、align、font、color 设置，默认 22 px、常规、水平居中、垂直居中。换行用显式换行符，不自动折行。图片 path 是相对 JSON 所在目录的本地 PNG 或 JPG 路径，须在该目录内。图件和说明文字使用不同节点。
- fill 和 stroke 默认为 none。lw 是线宽，dash 为布尔值，radius 控制圆角。颜色可写 #RRGGBB 或 @色名。复现采用测量色。原创可用 lake 的蓝、青绿、赭橙表示数据、建模、评价，indigo 可换为靛紫、蓝、赤褐，mono 用于灰度检查。主题只影响引用颜色名的项目。可用顶层 palette 覆盖单个色名。用标签、线型或位置辅助表达信息。
- 同一个复合模块可先写一个无文字、无填充、无边框的 rect，members 数组列出内部对象 ID。其矩形必须等于所含节点的最小外包框。当前脚本支持一层组合，连接线锚定该组。独立外框或标题可另设节点。
- 边用 source、target 标明方向。exit 和 entry 取 T、B、L、R，分别对应上、下、左、右的中点。via 仅写拐点坐标，例如 [[345,120],[345,360]]。保持相邻点水平或垂直，复现斜边时显式写 diagonal 为 true。arrow 默认为 true。需要并行分支时可用小方块作汇合点。PPT 的折线由多段原生连接符组成，首尾连接目标，移动后检查拐点。draw.io 中每条折线是带途经点的单条边。
- 页面不应挤满。结果图很小时，改为分图或精简流程。连线不可穿过标题、数字和不相关节点。检查结果图数值、量纲和指向是否与论证一致。两个格式都应试着改字、移动、替换结果图。重绘时先修改 JSON，再导入到新目录。

## 输出范围

普通 `render.py` 读取已确认的结构化描述。对 PDF 或截图使用 [论文图件复现模块](reproduction.md)，需要 NumPy，PDF 输入还需 PyMuPDF。使用 `reproduce.py` 测量候选框、拟合文字、编排公式并检查导出差异。默认输出一份 WPS 演示和 PowerPoint 共用的可编辑 PPTX，公式以文字和线条分组。复杂三维图和曲线按图中证据编写重绘脚本。列明保留为图片的对象与相应的数据或代码。

斜体文字设 `italic:true`。独立文本可设 `rotation`，以中心为基准顺时针旋转，单位为度。旋转后的外包框需目检。除布尔值外，虚线还可写成 `"dash":[4,3]`，表示实段和间隔各为线宽的 4 倍和 3 倍。

## 自定义矢量图层

可用 `kind="path"` 表示地图、热图、曲线或多边形。坐标使用全页绝对像素，`parts` 为路径数组，每段至少两个点，封闭区域至少三个点。节点须给出覆盖所有路径和线宽的 `x,y,w,h` 正外接框，留少量抗锯齿边距。普通线用 `closed=false`、`fill="none"`。相同颜色的多个面可共用一个对象。地理图层要先完成与实际边界的几何相交，不能仅在矩形图上叠加轮廓线。

```json
{"id":"observations","kind":"path","x":16,"y":16,"w":148,"h":68,"parts":[[[20,72],[60,25],[91,51]],[[108,20],[160,80]]],"stroke":"@data","lw":2,"fill":"none","closed":false}
```

未绑定数据的 path 在 PPT 中使用原生自由曲线，SVG 逐段输出多边形或折线。draw.io 将每个 path 存为独立的自定义形状（stencil），支持调色与缩放。需要逐点修改时，优先使用基础图元或修改源坐标后重绘。复杂路径宜按语义或色层分组，文字、坐标轴、比例尺和标注单独保留。这些静态路径的节点坐标与数据表不联动。

主题只作用于 `@键` 色值，对数据分级单独定义色标。可使用 lake、indigo、mono 或新增的 estuary、orchid、mineral、clay。对照资料见 [设计方法](design.md)。
