# 最小调用示例（示意，非正式案例结果）

用 Iris 数据（本课题固定案例之一）说明接口。正式案例由平台提供，此处仅说明调用方式。

## 1. 输入

`iris.csv`（150 行 × 5 列）：`sepal_length, sepal_width, petal_length, petal_width, species`。

## 2. 调用

```bash
# 探查：识别连续/分类列 + 图型建议
python scripts/viz_pipeline.py probe --dir ./input
# 分组比较箱线图（均值±SE 误差线）
python scripts/viz_pipeline.py plot --kind boxplot --table ./input/iris.csv --group species --value sepal_length --error se --out ./output/figs
# 自检：图上统计量与源数据一致
python scripts/viz_pipeline.py verify --table ./input/iris.csv --stats ./output/figs/figure_stats.json
```

## 3. 示意输出（标为示例）

- `boxplot.png`（300 dpi）+ `boxplot.pdf`（矢量，字体嵌入）
- `caption.md`：各物种 n=50、均值、中位数、SD，误差线 = 均值±SE，总 n=150
- `figure_stats.json`：图上每个统计量；`verify` 返回 `clean=true`

**注意**：以上为示意，用于说明接口与流程，不代表任何正式案例结果。
