# 流程定义与命令

使用 Python 3.10 以上版本。需要 python-pptx、lxml、reportlab、Pillow。PNG 可通过 PATH 中的 pdftoppm 或 PyMuPDF 渲染。Windows 优先采用微软雅黑、Arial 或 Times New Roman。其他环境可设置 FLOW_FONT 和 FLOW_FONT_BOLD 为覆盖所需字符的 TrueType 字体路径。

在技能根目录执行，输入路径可换成任务中 flow.json 的完整路径。导出文件全部以 flow 为文件名，任务目录中应保留 JSON 和图件。不要将导出目录指向已有手改稿的文件夹。

```powershell
python scripts/render.py work/flow.json --out work/draft
python scripts/render.py work/flow.json --theme indigo --out work/indigo
```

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

PPT 使用原生自由曲线，SVG 逐段输出多边形或折线。draw.io 将每个 path 存为独立的自定义形状（stencil），支持调色与缩放。需要逐点修改时，优先使用基础图元或修改源坐标后重绘。复杂路径宜按语义或色层分组，文字、坐标轴、比例尺和标注单独保留。源数据与图元不自动联动。

主题只作用于 `@键` 色值，对数据分级单独定义色标。可使用 lake、indigo、mono 或新增的 estuary、orchid、mineral、clay。对照资料见 [设计方法](design.md)。
