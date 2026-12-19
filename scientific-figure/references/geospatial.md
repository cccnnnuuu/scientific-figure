# 地理空间科研绘图

用 [geomap.py](../scripts/geomap.py) 画一至四幅同一研究区、同一物理量的区域栅格图，例如同月降尺度对比。保留每层原生分辨率、同一色标，用边缘剖面表达空间异质性。总图仍按研究问题选取布局。单图只需在 layers 中保留一层。仅在不需要经纬向剖面时将 `marginals` 设为 false。

## 第一次运行

从本技能目录执行。首次在选定 Python 3.10+ 环境安装地理模块依赖。已有依赖时直接绘图。仓库内含 [plot-function 源码和许可](../scripts/geospatial/_vendor/plot_function/LICENSE)，无需再单独克隆或安装上游项目。绘图不请求底图或上传研究数据。

```powershell
python -m pip install -r scripts/geospatial/requirements.txt
python scripts/geomap.py --demo --journal HESS --out out-map-demo
```

合成示例在临时目录建立一张 GeoTIFF、两个月的 NetCDF 和带孔洞的 GeoJSON，按月份选择其中一幅细网格。若需要一套可替换的配置和示例输入，可单独运行 `python scripts/geospatial/demo.py --out sample-input`。输出目录须为空或尚不存在。

## 从研究资料创建配置

先确认边界代表研究对象。对照原始元数据核实期间、度量、距平基准和有效值。栅格只有矩形显示范围时，仍要提供真正的研究区多边形。缺少研究区时，先查项目数据或向用户说明；不要把行政区或外包矩形当成水文研究区。模型输出采用校正前还是校正后应按研究过程确定。

下面的字段值是写法示例。将实际配置保存为 UTF-8 的 `map.json`。相对路径以这份 JSON 所在目录为准。

```json
{
  "title": "研究区地下水储量异常",
  "variable": "GWSA",
  "unit": "mm",
  "period": "2020-12",
  "reference_period": "2004–2009",
  "language": "zh",
  "boundary": "plain.shp",
  "layers": [
    {"name": "原始", "path": "before.nc", "variable": "gwsa"},
    {"name": "降尺度后", "path": "after.tif", "period": "2020-12"}
  ],
  "palette": "RdBu",
  "map_key": true
}
```

```powershell
python scripts/geomap.py map.json --out out-map
```

| 选项 | 使用约定 |
|---|---|
| title / variable / unit | 必填。分别为图题、色标物理量名和共同显示单位。标题用短语。单位写成 mm、mm/yr、°C 等纯文本 |
| boundary | 必填。带 .prj、.shx、.dbf 的 SHP 或 WGS84 GeoJSON。合并各面，保留岛屿和孔洞。矢量边界按 CRS 转为 WGS84 |
| layers | 必填。每项有唯一 name 和本地 path。各层必须覆盖完整研究区，允许区内有缺测值 |
| period / reference_period | 同一次对比的观测期和参考期。建议用 YYYY-MM。记录参考期供追溯，须人工确认各产品使用同一基准。无时间标签的文件根据数据说明核对，程序无法独立证明其日期 |
| language / synthetic | 支持 zh、en。翻译标题和图层名需要直接填写目标语言。合成示例设置 synthetic 为 true 并在标题注明示意 |
| levels / palette | 共同的递增分级边界，须覆盖全部有效值。默认从全图数据计算。可提供 Matplotlib 色带名或对应每档的十六进制颜色数组。正负距平的分界应落在 0。离散色块等宽，按实际断点读值 |
| missing_color / extent | 缺测默认灰色。extent 为西、东、南、北四个经纬度，必须包住完整多边形。显示范围不参与裁剪统计 |
| marginals / spread | 默认均为 true。依次控制边缘曲线、均值上下各一个带内空间标准差的阴影。关闭显示仍保留统计表 |
| profile_limits / map_key | 可指定共用数值轴范围 [最小值, 最大值]，不得截断曲线或阴影。map_key 开启指北和参考比例尺，指定期刊时默认开启 |
| stem / dpi / width_mm | 文件名主干只用字母、数字、中文、下划线和连字符。PNG 默认 600 dpi。物理宽度以毫米指定，期刊任务优先用目标刊对应版宽 |

### 图层数据

- 栅格输入须为 WGS84 等间距的一维经纬度网格。每个方向至少两个点。旋转栅格、投影坐标、非结构格网、二维曲线网格、全球及跨日界线数据请先按科学用途转换为区域规则网格并记录方法。投影转换应保留物理量含义，禁止默认插值改变原始分辨率。
- GeoTIFF 多波段时指定从 1 开始的 `band`。读取内部掩膜、NoData、比例和偏移。先核对时间标签，没有标签时须核对来源。
- NetCDF 指定图层 `variable`。若时间维有多条记录，`period` 仅选择唯一匹配的记录。用 `sel` 和 `isel` 明确选层或精确时间，不能用月名替代月平均。必要时用 `latitude`、`longitude` 指定坐标名。部分 Windows 环境下路径含中文需要将 NetCDF 读入内存，大文件建议用纯英文路径。
- 规则网格 CSV 默认列为 lon、lat、value，可用 `longitude`、`latitude`、`variable` 指定。可按 `product` 和 month 列选数据，valid 为 0 时按缺测处理。稀疏数据需能还原完整网格。已知 GDAL 仿射参数时同时给出 `transform` 六参数、`shape` 两个数 [行数, 列数] 和从 0 开始的 row、col 列。监测井散点须走独立的站点绘图流程。
- 图层 `unit` 是源单位，顶层 `unit` 是显示单位。单位有差异时显式提供 `scale` 或 `offset`。换算为原值乘 scale 后加 offset。用 `nodata` 指明额外的无效值，真实零值保留。

## 如何复核

1. 核查 source/checks.json 的输入文件摘要、范围、有效面积、分辨率、极值和均值。各层分别以像元与研究区相交的 WGS84 椭球面积加权，覆盖率分别按有效交叠面积除以全部交叠面积计算。两层有效区域不一致时，不能把均值之差直接解释成模型误差。
2. 查看 source/marginals.csv。上方横轴为经度，按列跨纬度平均。右侧纵轴为纬度，按行跨经度平均。以带内有效面积再次加权应还原区域均值。空带留白且不跨空带连接。标准差描述空间变异，不能作置信区间。
3. 按目标印刷尺寸看 PNG 和 PDF，复核经纬位置、色标、孔洞、缺测、文字和比例尺。比例尺按地图中央纬线的 WGS84 测地距离计算，经纬网显示采用中央纬线校正的等距圆柱布局。
4. 一次交付一份 PPTX、draw.io、可编辑 SVG、矢量 PDF、PNG 和 source。地图分色阶合并为矢量面，文字、边界和曲线可以分别修改。逐像元更改需要改数据再重绘。source/map.json 和 CSV 是已掩膜、已换算的原生网格子集。按 source/README.md 离线重绘，扩大边界须重新读取原文件。数据与重绘目录仅在当前任务内保留。

## 期刊和扩展

指定一刊时用 `python scripts/geomap.py map.json --journal HESS --out out-hess`。也支持 JoH、JoH:RS、RS、ESSD。自动按已有配置预设版宽、导出主文件并运行预检，查阅 audit.md。期刊日期和适用范围见 [投稿预检](journals.md)。用英语输出时明确填写英文标题和层名。按实际稿件检查投稿文件名、地图规范、色彩及字号，预检不能替代作者审查。多刊对同图的预检可以对同一文件调用 audit.py，无需重复交付 PPTX。

需要显著性打点、趋势或站点分布等专门图时可在自定义脚本中使用随附的 [journal.py](../scripts/geospatial/_vendor/plot_function/journal.py)。先把 scripts 加入模块搜索路径，再用 `from geospatial._vendor import plot_function as pf`。显著性从实际检验或掩膜读取。自定义图层需另行实现可编辑导出与核验，不能声称已通过通用地图命令实现。
