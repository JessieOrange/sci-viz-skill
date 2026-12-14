---
name: sci-viz
description: >-
  科研数据可视化：按数据结构与分析目的选择图型、用色盲友好且灰度可辨的编码作图、自动生成
  含单位与误差线定义的图注，并导出 300 dpi PNG 与字体嵌入的矢量 PDF。图上每个统计量由脚本
  计算并写进侧车文件，verify 重算比对，保证图与源数据一一对应、可直接投稿、可按记录复跑。
---

# 科研数据可视化

把一份科研数据做成"可直接投稿、无需二次修补"的图件：选对图型、编码可读、标注齐全、发表级导出，
并且图上每个视觉元素都能与源数据一一核对、整个过程能按记录重跑。

## 何时使用

- 需要把数据画成可进论文/报告的图：分组比较、分布、相关、趋势、多变量关系。
- 输入是 CSV 或 SQLite 表（本课题固定案例含 UCI Concrete/Iris/Wine）。
- 需要交付：图件 + 绘图代码 + 图注 + 统计侧车（可逐元素核对）。

## 不做什么（硬约束，正对通用 Agent 绘图失败模式）

1. **图表类型与数据结构匹配**：无序分类比较不用饼图；时间序列不画并列柱；面积/角度不用于精确比较（位置/长度优先）。
2. **坐标轴不截断基线**：条形图基线必须从 0 开始；对数轴不误当线性轴。
3. **编码可读**：色盲友好 + 灰度可辨配色；类别过多不分面硬塞一张图。
4. **标注齐全**：轴标目带单位、图例、误差线定义（SD/SE/CI 明确标注）、样本量、统计方法；图注独立于正文可读。
5. **发表级导出**：300 dpi PNG + 矢量 PDF（字体嵌入，`pdf.fonttype=42`，无 Type3）；中文不乱码；尺寸匹配期刊栏宽。
6. **图上数字与源数据一致**：每个统计量由脚本算，写进 `figure_stats.json`，`verify` 重算比对。

## 工作流程（按顺序执行）

### Phase 0 — 读题与定位数据

读 `/input/case.json` 与 `task.md`，确认可视化目的（分布/比较/相关/趋势/构成）。
用 `probe` 探查数据结构与图型建议：

```bash
python scripts/viz_pipeline.py probe --dir <输入目录>
```

脚本按字段类型（连续/分类）给出推荐图型与理由。

### Phase 1 — 快照

```bash
python scripts/viz_pipeline.py snapshot --dir <输入目录> --out /app/work/snapshot
```

### Phase 2 — 选图型与编码（读 `references/viz_rules.md`）

按数据类型 + 分析目的选图型：
- 连续变量按分类分组 → **boxplot**（位置+长度编码，叠加均值±误差线）；
- 两个连续变量 → **scatter**（位置编码）；
- 多连续变量相关 → **heatmap**（颜色编码，附色标范围）；
- 分类汇总 → **bar**（基线从 0）；
- 单变量分布 → **hist**。

### Phase 3 — 出图

```bash
# 分组比较
python scripts/viz_pipeline.py plot --kind boxplot --table <表> --group <分组列> --value <连续列> --error se --out /app/output/figs
# 相关
python scripts/viz_pipeline.py plot --kind scatter --table <表> --x <列A> --y <列B> --hue <分组列> --out /app/output/figs
# 相关矩阵
python scripts/viz_pipeline.py plot --kind heatmap --table <表> --out /app/output/figs
```

`--error` 可选 `sd`（标准差）/ `se`（标准误）/ `ci`（95% 置信区间），图注里明确标注含义。
每次出图自动生成：`*.png`（300 dpi）、`*.pdf`（矢量）、`caption.md`（图注）、`figure_stats.json`（图上统计量）。

### Phase 4 — 自检（图上数字与源数据一致）

```bash
python scripts/viz_pipeline.py verify --table <表> --stats /app/output/figs/figure_stats.json
```

重算图上每个统计量（n/均值/中位数/SD/相关系数），与 `figure_stats.json` 比对；不一致则修正。

### Phase 5 — 组装 result.json

```bash
python scripts/viz_pipeline.py assemble --case-id <case_id> \
  --stats /app/output/figs/figure_stats.json --caption /app/output/figs/caption.md \
  --figures "boxplot.png,boxplot.pdf" \
  --snapshot /app/work/snapshot/snapshot_manifest.json --out /app/output
```

## 输出结构（/app/output 下）

- `result.json`：结构化结果（case_id、状态、主结果、图上统计量、复现信息、不确定性）。
- `figs/*.png`（300 dpi 位图）+ `figs/*.pdf`（矢量，字体嵌入）。
- `figs/caption.md`：独立可读的图注（样本量、误差线定义、统计方法）。
- `figs/figure_stats.json`：图上每个统计量（供 verify 逐元素核对）。
- `snapshot/`：原始文件哈希。

## 异常与边界

- **缺失/异常值**：绘图前说明口径（剔除还是标记），不静默处理；图注里注明。
- **类别过多**（>12 类）：不分面硬塞，改为"取 top-N + 其余合并"并注明。
- **导出失败 / 字体缺失**：报错停止，说明缺哪个字体，不产出乱码图。
- **样本量不足**：不画误差线，图注注明"n 过小无法估计误差"。
- **单位不明**：轴标目不臆造单位，记录"单位待确认"。

## 自查清单（提交前）

- [ ] 图型与数据结构/分析目的匹配，未用饼图比无序分类。
- [ ] 条形图基线从 0 起；对数轴未误当线性。
- [ ] 色盲友好 + 灰度可辨；类别未过多硬塞。
- [ ] 轴标目带单位、图例、误差线定义、样本量、统计方法齐全。
- [ ] 图注独立可读。
- [ ] 300 dpi PNG + 矢量 PDF（字体嵌入、无 Type3、中文不乱码）。
- [ ] `verify` 通过：图上每个统计量与源数据一致。
