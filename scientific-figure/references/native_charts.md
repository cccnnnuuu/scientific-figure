# 可编辑数据的 PPT 图表与线宽适配

在 `scientific-figure/` 内运行。使用项目依赖中的 python-pptx 和 XlsxWriter 生成嵌入式工作簿，生成环境不依赖 Office。编辑时用支持内嵌表格的 WPS 演示或 PowerPoint 和配套表格组件。

## 从示例开始

```powershell
python scripts/render.py assets/native_charts.json --out work/native --strict
```

打开 `work/native/flow.pptx`。第一幅为合成的月距平，第四个月留空。点中图表后，在 WPS 的「图表工具」或 PowerPoint 的「图表设计」里选「编辑数据」。把 Data 的 B7 从 19 改成 5，按回车，等待蓝线、红点和图例更新。第二幅是原生 XY 散点，第三幅是两组柱形。先用副本演练。

可复制的委托示例

> 用 $scientific-figure 读取我提供的月表和测试集，按列名与单位核对日期、缺测及参考值。把时间序列和 XY 散点做成能在 PPT 里编辑数据的原生图表，放在流程图结果区。按我的组会汇报.pptx 的实际页宽页高预先适配字号和线宽，留 3 mm 边距。另附同源矢量稿与绘图源码。请说明各图能改哪些列，并用副本验证刷新效果。

## 先选页面，再粘贴

```powershell
python scripts/render.py work/flow.json --strict --pptx-like "组会汇报.pptx" --pptx-margin 3 --out work/for-talk
python scripts/render.py work/flow.json --pptx-size wide --out work/wide
python scripts/publish.py work/flow.json --journal JoH --pptx-like "组会汇报.pptx" --out work/journal
```

- `render.py`、`publish.py`、`draw_architecture.py` 和 `reproduce.py build` 都接受下列页面参数。架构图与复现模块只对目标页面做适配，不会从旧图或像素中推断原表。
- `--pptx-like` 只读取目标 PPTX 中的页面尺寸。不会打开或修改汇报，也不会复制其内容、背景、主题和占位符。页面大小须与最终粘贴的文件一致。
- `--pptx-size` 取 `wide`（1280 × 720，约 33.87 × 19.05 cm）、`standard`（960 × 720，25.4 × 19.05 cm）或 `source`。该选项与 `--pptx-like` 二选一。相同宽高比的页面也可能有不同物理大小。
- 也可在布局根节点写 `"pptx":{"preset":"wide","margin_mm":3}`，或 `"pptx":{"width":1280,"height":720}`。尺寸使用每英寸 96 个布局单位。命令行覆盖布局中的同类设置。未指定时沿用源画幅。边距以毫米为单位，显式传 0 可取消已设边距。
- 按可用宽高计算同一个缩放系数，留白居中。导出前统一调整坐标、路径、边框、连接线、字体、图表线、趋势、网格和标记。Office 标记尺寸会取整，范围为 2 至 72 pt。只调整 PPTX，期刊版宽和静态画幅独立。
- 在页面空白处单击后全选对象，复制到同尺寸目标空白页，选「保留源格式」，不要再整体拉伸或压缩。若要缩到页内某块区域，优先通过边距或重新排版实现。原生图表与图形的线宽以磅保存，软件二次缩放时可能采用不同规则。已有的手工粘贴稿不会被自动改写。

## 把实测值放进图表

在 [布局文件](flow.md) 的 `nodes` 中增加对象。下例仅含教学数值。实际项目应由 Python 从经核对的 CSV、表格或模型结果生成数组，保留列名、日期、单位与重绘代码。

```json
{
  "id": "time", "kind": "chart", "x": 20, "y": 20, "w": 680, "h": 400,
  "chart": {
    "type": "line", "title": "年趋势", "unit": "mm/年", "summary": "slope",
    "categories": [2020, 2021, 2022, 2023],
    "x_axis": {"step": 1, "title": "年份"},
    "y_axis": {"min": -20, "max": 20, "step": 10, "title": "距平 (mm)"},
    "series": [{"name": "年均距平", "values": [8, 2, -4, -5],
                "marker": "circle", "color": "#246B99", "lw": 2.5, "trendline": true}]
  }
}
```

| 需求 | 数据和选项 |
|---|---|
| 折线或柱形 | `type` 取 `line` 或 `column`。共享 `categories`，每个系列提供 `name` 和等长 `values`。柱形并排显示。 |
| 时间轴 | 折线可设 `date_axis:true`，日期使用递增的 YYYY-MM-DD。横轴 `time_unit` 可取 `days`、`months`（默认）或 `years`，同一单位内只能有一条记录。按完整日历补索引，确实缺测的位置填 `null`，避免省去时间点后跨缺口连线。 |
| XY 散点 | `type:"scatter"`。每个系列各自提供等长的 `x_values` 和 `values`。横坐标使用真实数值。默认只有点，`connect:true` 按输入顺序连接。需要 1∶1 辅助线时设 `identity:true`，声明 X 轴最小、最大值，核准两轴的单位、范围与比例。 |
| 密度散点 | 在单个 XY 数据集上设 `density:{"bin":10,"step":5}`。在 X、Y 上按边长 10 的网格分箱，按每箱点数分级，1–5 为第一档，6–10 为第二档，末档包含更高频数。可指定 `x_origin`、`y_origin` 和 2–24 个 `colors`。保留原始点位置，使用圆点，不连线。色级数 × 点数不超过 500,000。通用节点在下方生成独立可编辑的频数色标。 |
| 线型和标记 | 每个系列可设 `color`、`lw`、`dash`、`marker`、`marker_size`。标记支持 none、circle、diamond、square、triangle。线性趋势用 `trendline:true`，可指定 `trend_color` 和 `trend_lw`。折线按时间或类别轴拟合，非等间距的数值自变量建议用 XY。 |
| 轴和正文 | `x_axis`、`y_axis` 支持 `title`、`step`、`grid`、`format`。数值轴和日期轴另支持 `min`、`max`。日期常用 yyyy 或 yyyy-mm，数值常用 0.0 或 0%。布局中的 `font_size`、`title_size`、`axis_lw`、`grid_lw` 使用布局单位。固定轴范围之外的点可能不可见。 |
| 位置微调 | `chart.plot` 为 PPT 绘图区左、上、宽、高占整个图表的比例。适用于并排等轴或紧凑子图。要为标题、图例、刻度留出空间，分别查看两种软件的显示结果。 |

## 让数据标注一起更新

`summary` 用于单数据集。动态数值由 Data 表中的公式计算，原生图例从 F2 读取，避免部分 WPS 版本的联动标题留空。标题、单位和坐标范围仍需与数据含义一致。

- `highlight` 配合折线系列内从 0 开始的 `highlight` 序号使用。C 列引用该位置的数值，单独显示高亮点。标题可写所选日期，更换日期本身时同步核对标题。
- `slope` 配合连续整数年份、完整的年均值和内置线性趋势线。F4 用 SLOPE 按年份计算斜率。保持年份连续，避免类别轴和实际年间隔不一致。
- `metrics` 用于完整的 XY 配对数据，X 为有变异的参考值，Y 为估计值。F4 至 F7 分别计算样本数、R²（1 − SSE / SST）、MAE 和 RMSE。密度图隐藏的 Calc 表按箱计数，未落入当前色级的样本返回 #N/A。

## 已有流程图和核验

现有的 `path` 和整页图片不会自动产生可编辑数据。已有原表和精细矢量稿时，可在包住对应统计子图的透明 `rect` 分组上添加 `chart` 字段。PPTX 用一个原生图表替换该组，跳过全部旧成员。其他格式保留手排图层。密度色标、外置图题等要放在组外。仅需替换分组中的部分范围时，用 `chart.box` 指定画布上的绝对 `[x,y,w,h]`，该组不能直接接连接线。自定义矢量稿和 `chart` 必须由同一份数据重新生成并分别核对。

导出后会核对页面大小、线宽、每个图表的内嵌表、数据范围、缓存与关键统计标注。建议在副本中改一个现有数值，等表格算完且图面刷新后关数据窗口并保存，重开再检查一次。大数据密度图重算可能需要等待。新加行、删行、换单位或改变分箱规则时，从源数据重绘或同步修改所有引用区域。各图表工作簿互相独立。编辑不会回写源表、地图、其他图和导出的静态文件。分发 PPTX 前须确认内嵌数据可以共享。
