# 从目标版宽到交付文件

先用作者指南确定稿件阶段、图号、内容类别和排版宽度。规则集中在 [profiles.json](../journals/profiles.json)，同出版社共用规则，各刊可覆盖。修改规则同时记录对应 URL、复核日期、适用范围和建议/要求。投稿前在线核对作者指南最新页，没能核实时说明沿用快照。已有论文只作视觉参考。

在技能根目录运行。Python 3.10+ 安装 python-pptx、reportlab、lxml、Pillow、PyMuPDF。若绘图和检测用不同环境，可用 --audit-python 指定装有 PyMuPDF 与 Pillow 的解释器。使用新目录，保留源文件。

先在当前 Python 环境下确认绘图和预检依赖。publish.py 会依次检测指定解释器、绘图解释器和 PATH 中的 python，选择可运行预检的环境。无法使用系统字体时，设置 FLOW_FONT 和 FLOW_FONT_BOLD，指向具备所需字符的 TrueType 字体文件。

```powershell
python scripts/publish.py --plan --journal "JoH:RS"
python scripts/publish.py flow.json --journal ESSD --panels 4 --maps 2 --number 3 --out release
python scripts/publish.py flow.json --journal all --out five
python scripts/audit.py prior.pdf --journal HESS --width-mm 177 --maps 2 --panels 5 --out measured
python scripts/audit.py prior.png --journal RS --kind combination --width-mm 170 --out measured_png
```

## 绘图前

- 选定用户的最终版宽，使用 --width-mm 覆盖默认值。JoH 和 JoH:RS 共用 Elsevier 的整版参考 190 mm。ESSD / HESS 的 177 mm 与 RS 的 170 mm 是试排选择，可按模板调整。普通文字 7 pt 是项目检查目标，正常正文优先 7–9 pt。对于画布宽 W、目标宽 B 毫米，布局字号 size 至少为 7 × 25.4 × W / (72 × B)。多面板在 JSON 顶层标明 panels 和 maps 数量，或通过 CLI 指定。无子图时为 0。
- 正文插图用英文，图题和解释写在稿件中。组合面板字母用 (a)、(b)，坐标标作 115° E。地图保留原始边界与尺度、单位和色带，检查坐标、比例尺与指北针。颜色之外尽量用线型或符号补充。用户要中文或严格复现时保留该版本，另做适配稿。
- 为位图选择 --kind photo（连续色调）、line（纯位图线稿）或 combination（混合，默认）。纯矢量不设 DPI。PDF 若有不同类型嵌图，请分项复核，脚本按所选类别保守检查最小有效分辨率。位图必须由数据或原始高质量材料按目标尺寸生成，不放大截图或只改元数据。
- 旧文件仅做核查可直接用 audit.py。若只有原图，按复现模式先重建可编辑布局并复核。已有绘图源码时，优先从源码重排和重绘。科学数据、翻译和删减不交给自动缩放处理。

## 导出与复检

- publish.py 默认只生成一份 `editable/flow.pptx`，WPS 演示和 PowerPoint 共用。第 1 页是原始排版，若自动调整字号产生不同排版，则各占后续一页，相同排版复用同一页。`summary.json` 和各刊 `build.json` 的 `pptx_slide` 给出对应页码。原尺寸 flow.png 仅预览。各刊 SVG、PDF 按物理宽度写入，PNG 由对应 PDF 直接渲染。只在现有文本框容得下且估算文字不碰撞时增大过小文字，调整后保留该刊的 draw.io 和布局来源。个别标签可以 lock_size=true 锁定，严格复现时可用 --no-fit。检查器不做自动翻译或强行压缩内容。
- 阅读 summary.json、每刊 audit.md 和 build.json。失败或提醒时，在源布局处理拥挤、文字、标注、原始图片等问题，重画至新目录并再检查。不能修正的项明确说明。只在实际复核后汇报通过项。命令成功不表示已获期刊认可。常规模式要求不符退出 2，--strict 同时对提醒和待复核退出 2，运行故障也会返回非零。分析独立位图无法测字号。地图检查匹配可提取文字，重叠检查基于估算字框，均需目视确认。
- 默认输出文件夹，不自动生成 ZIP。期刊归档提示保留在 audit.md，summary.json 的 package 指向当前交付文件。只有用户明确要求制作投稿压缩包时才给 publish.py 添加 `--submission-zip`。这一选项对 JoH、JoH:RS 的独立 PDF 无影响。RS 的 figures.zip 只含扁平化 PNG，ESSD、HESS 的 figures.zip 为录用后单图示例，初审仍须整稿。若需整稿多图归档，再按最终图号把全部主图放在同一个 ZIP 根目录，排除审计记录、脚本和编辑源。
- 脚本检查单张正文图。逐项复核图注、作者权益与地图来源、AI 使用披露、图文对应、按最终尺寸阅读、可编辑稿显示、整稿限额和投稿系统要求。图像规范不代表选刊范围、科学质量或数据要求合格。
