# sci-viz — 科研数据可视化 Skill

一个可被 Agent 调用的科研可视化 Skill：按数据结构与分析目的选图型、色盲友好+灰度可辨编码、
自动生成带误差线定义的图注，导出 300 dpi PNG 与字体嵌入的矢量 PDF，并保证图上每个统计量可逐元素核对。

## 核心特性

- **选型有据**：数据类型 × 分析目的 → 图型决策表，禁用饼图比无序分类、并列柱画时间序列。
- **编码可读**：Okabe-Ito 色盲友好配色 + 灰度可辨线型/标记；位置/长度优先。
- **标注齐全**：轴标目带单位、误差线定义（SD/SE/CI）、样本量、统计方法，图注独立可读。
- **发表级导出**：300 dpi PNG + 矢量 PDF（`pdf.fonttype=42` 字体嵌入，无 Type3）。
- **可核验**：图上统计量写进 `figure_stats.json`，`verify` 从源数据重算比对。

## 目录

```
SKILL.md                   工作流与硬约束
scripts/viz_pipeline.py    确定性绘图流水线（probe/snapshot/plot/verify/assemble）
references/viz_rules.md    选型/编码/标注/导出规则
examples/minimal_example.md 最小调用示例（示意）
```

## 依赖

- Python ≥ 3.9，`pandas`、`numpy`、`scipy`、`matplotlib`（平台 `scientific-python` 工具提供）。
- 中文字体：系统中文字体（Droid Sans Fallback 等），缺失时自动回退 DejaVu Sans 并在图注注明。

## 调用方式

Agent 按 `SKILL.md` 的 Phase 依次执行；脚本命令均以 `python scripts/viz_pipeline.py <子命令> ...` 调用，
返回 JSON。

## 适用与限制

- **适用**：分组比较（boxplot/bar）、相关（scatter/heatmap）、分布（hist），发表级导出。
- **不适用**：实验设计、统计方法创新、论文写作、图像后期美化（题面明确排除）。
- **限制**：单位以题面材料为准，口径不明不臆造；中文字体缺失时如实注明。
