# 把数据关系画出来

时间序列、XY 散点、密度散点和分组柱形有原始数据时，优先按 [原生图表与线宽适配](native_charts.md) 生成 PPTX。以同一份数据生成矢量稿，核对横纵坐标、单位、缺测和统计口径。需要“编辑数据”的子图也要单独绑定，整页分组不会自动生成工作簿。

区域地图和同月多网格比较优先使用 [地理空间科研绘图模块](geospatial.md)，其中包含输入格式、真实多边形裁剪、按交叠面积统计和可编辑导出。这里的独立统计片段可用于验证或定制其他版式。

方法取自对图件的分析。以下是可复用的 Python 实现思路，不推断原作者的软件或代码。能用数据直接表达的转换，优先给出真实的小样本。参照索引时用 `python scripts/cases.py --id 01-71 06-22` 核对借鉴点和文件。

| 案例 | 画面要回答的问题 | 实现方式与检查 |
|---|---|---|
| 01-71 | 细尺度增加了什么细节 | 用一个仿射变换从栅格行列生成定位框和放大窗，保留行列方向。整除像元数还要核对原点与投影。窗口与主图使用同一个值到颜色的函数。 |
| 06-22、06-29 | 哪个站点对应哪段记录 | 经纬度投影后按纵坐标排序，向两侧分配曲线，优先减少交叉。跨单位序列用上下两轨。每段连续的有效月份单独画折线，禁止跨缺测连接。 |
| 01-64、02-61 | 某条纬带何时异常 | 以同一个纬度边界数组画图、剖面与时间矩阵。计算每个像元与研究区的交叠面积作权重。用分母二次加权核验区域均值。 |
| 06-06、02-31 | 模型偏差集中在哪个时段 | 用 pandas 按月份和样本 ID 对齐，检查重复。观测、模拟与残差共享横轴，标明正负含义。在共同有效样本上计算指标并附 n。 |
| 05-01、05-23 | 误差的主体和尾部有何不同 | 原始样本可用 numpy.histogram2d、matplotlib.hexbin 或分组分位数。若用小提琴图需说明核密度、边界和样本数。仅有摘要值时标示可证实的统计量。 |
| 03-05、01-08 | 哪一层是哪一个时刻 | 用三维数组的索引生成错位投影，先远后近。把实际选中像元的四角逐层映射。抽绘层数与真实维度分别标注。 |
| 01-26、04-07 | 哪些数据在什么位置融合 | 先写出依赖表，再按有向边排布。并行输入共用汇入点。拼接、相加、残差和监督信号分别标明。局部展开用细线，避免被理解为另一条数据流。 |

## 两个可移植的计算片段

```python
import numpy as np

def latitude_means(values, area):
    # values[时间, 行, 列]，area[行, 列] 为边界内的相交面积，须同一网格
    v = np.ma.asarray(values, dtype=float).filled(np.nan)
    a = np.ma.asarray(area, dtype=float).filled(0)
    assert v.ndim == 3 and v.shape[1:] == a.shape and np.all(a >= 0)
    w = np.where(np.isfinite(v), a, 0.0)
    sums = (np.where(w > 0, v, 0.0) * w).sum(axis=2)
    den = w.sum(axis=2)
    bands = np.divide(sums, den, out=np.full_like(sums, np.nan), where=den>0)
    return bands, den  # 区域均值用 den 再加权，不能平均各行

def detail(grid, transform, row, col, n=5):
    # transform 为 rasterio 的像元边界仿射变换，返回坐标仍属栅格 CRS
    assert row >= 0 and col >= 0 and n > 0 and grid.ndim == 2
    part = grid[row:row+n, col:col+n]
    assert part.shape == (n, n)
    corners = [transform * (col+i, row+j) for i,j in [(0,0),(n,0),(n,n),(0,n)]]
    return part, corners
```

行号必须对应等纬度带才可直接用上例。投影网格应先求与纬带的交叠面积。测地面积可用 pyproj.Geod，等积投影范围内也可计算平面面积。逐月输出有效面积和样本数。零面积的纬带、缺测值和真实零值需要分开渲染。对整幅图统一记录输入文件、月份、单位、色阶、边界与标注规则。不要把水位变化直接写成储量变化。
