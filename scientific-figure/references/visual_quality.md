# 架构图视觉检查

在技能根目录运行 [visual_audit.py](../scripts/visual_audit.py)，输入绘图源码目录中的布局 JSON。检查器读取图元、分组及连接器，不改动布局。使用新的结果目录，避免覆盖已有报告。

```powershell
python scripts/visual_audit.py source/layout.json --out review/visual
python scripts/visual_audit.py source/layout.json --width-mm 190 --min-pt 7 --out review/print
```

第二条命令用 190 mm 和 7 pt 演示如何按指定版宽估算标签字号。实际目标请从相应的期刊配置读取。省略 `--width-mm` 时优先使用布局的 `width_mm` 或 `components.design.target_width_mm`。缺少版宽时只测画布几何，无法检查物理字号。

先看 `visual_audit.md` 的复核位置，再用 `visual_audit.json` 中的 `ids`、`pairs` 和 `missing_flow` 定位问题。JSON 中的 `status` 有三种取值。

| 状态 | 处理建议 |
| --- | --- |
| `fail` | 核对模型节点映射、缺失的连线或越界图元。修正后重新出图 |
| `review` | 打开成图复核具体位置。上下标、穿越分组空白、简写算子等可能合理 |
| `pass` | 已测规则未发现异常。继续核查未覆盖的部分、研究含义与实际排印效果 |

`info` 说明未覆盖的项目，不影响上述状态。命令行默认仅在输入无效、执行出错或 `fail` 时返回非零状态。加 `--strict` 后 `review` 也返回 2。需要核对导出文件的格式、字体嵌入和实际尺寸时继续运行 [期刊预检](journals.md)。

## 指标如何解读

| 指标 | 计算方法与边界 |
| --- | --- |
| 语义覆盖 | 统计能从 `components` 找到 `kind`、`op` 或 `visual` 的原生分组。旧布局缺少标注时仍检查形状和几何。未识别的注意力面积与逻辑连线数记为 `null` |
| 单框加文字 | 逐组读取 `members`，恰好一个矩形或圆角矩形加文字算一组。分母为全部原生分组，包括公式与说明。同一张图换分组方式也会改变占比 |
| 组件画法 | 若标为卷积、特征矩阵、向量拼接等图形化组件的对象实际只画了单框加文字，列出其 ID。可选用特征块、分段向量或数据矩阵。对于有独立详图的主干，可以保留简写 |
| 字符与面积 | 统计标签字符，累加按导出字体估算的标签包围框面积后除以画布面积。包围框包含空白，交叠可重复计入。缺少字体或字形时退回布局文本框，并单独提示 |
| 注意力细节 | 按已识别的注意力图分组外框统计面积。用矩阵行列数与外框估算格距，堆叠示意可能高估正面格距。若正面矩阵的矢量填色路径数量与单元格数吻合，还会统计实际色阶和主色占比。高占比可能源于真实分布，不据此调色 |
| 标签对比度 | 对单个有色底框内的纯色标签按 sRGB 相对亮度估算对比度。透明底、叠图、变量渐变与未解析的调色板引用需要看图复核 |
| 复核备注 | 用有限的中英文关键词查找可能误留在图内的检查清单。人工判断该移入复核报告的内容和读者需要看到的不确定性说明 |
| 连线几何 | 按 `edges` 的折线中心检查穿字、穿第三方分组与严格相交。共端点、T 形汇合、重合线段和边界接触不算严格交叉。自由端点所在的组不算第三方。线宽、箭头尖端与手绘路径需看图复核 |
| 逻辑流 | 有 `architecture.flow` 时，用 `node_groups` 将计算节点映射到物理分组。按连接器的 `logical` 或实际起终点核对预期有向边，拼接段可用 `segment_of` 标记所属组。缺少清单的旧布局仅提示核查范围 |

检查器用下列初始阈值提示排版风险。它们只用于选图和复核，不属于期刊要求，也不代表美观程度的评分。

- 至少 8 个分组且单框加文字占比达到 75%。
- 标签包围框累计面积达到画布面积的 18%。
- 注意力图估算最小格距不足标签字号中位数的一半。
- 简单文字框中前景与背景的对比度低于 3∶1。
- `Canvas.text` 记录了超过 5% 的字号压缩。

## 接入自定义构图程序

在 `scripts` 模块路径中调用。可将 `Canvas.spec` 直接传给 `analyze`，也可以传 [render.read](../scripts/render.py) 返回的布局对象。

```python
from pathlib import Path
import render
from visual_audit import analyze, write_report

layout = render.read(Path("source/layout.json"))
report = analyze(layout, width_mm=190, min_pt=7)
write_report(report, Path("review/visual"))
for issue in report["issues"]:
    print(issue["severity"], issue["code"], issue["ids"])
```

比较多个版本时保留相同的版宽、测量字体和研究问题，区分综合方法图与局部算子图。即使逻辑边全部匹配，也只能说明图中标注与声明的流向一致。仍需结合模型前向记录核对切片、拼接、共享权重和训练支路，并在展示软件里检查文字和连线。
