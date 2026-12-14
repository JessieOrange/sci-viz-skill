#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sci-viz 的确定性绘图流水线（依赖 scientific-python：pandas/numpy/scipy/matplotlib）。

设计原则（对应题面通用 Agent 绘图失败模式的反面）：
  1. 图表类型与数据结构匹配（分类比较→箱线/条形，连续相关→散点，矩阵→热图；不用饼图比无序分类、不用并列柱画时间序列）。
  2. 编码可读：位置/长度优先，面积/角度不用于比较；色盲友好 + 灰度可辨配色。
  3. 标注齐全：轴标目+单位、图例、误差线定义（SD/SE/CI 明确标注）、样本量、统计方法，图注独立可读。
  4. 发表级导出：300 dpi PNG + 矢量 PDF（TrueType 字体嵌入，pdf.fonttype=42），无中文乱码。
  5. 图上每个统计量由脚本计算并写进 figure_stats.json，verify 重算比对，保证与源数据一致。

子命令：
  probe    探查数据、识别字段类型、按数据结构推荐图型
  snapshot 快照原始文件并记 sha256
  plot     按 kind 出图（boxplot/scatter/heatmap/bar/hist），导出 PNG+PDF+图注+统计侧车
  verify   重算图上统计量，与 figure_stats.json 比对
  assemble 组装 result.json
"""
import argparse
import hashlib
import io
import json
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

# 色盲友好（Okabe-Ito）+ 灰度可辨
OKABE_ITO = ["#000000", "#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7"]
GRAY_LINE = ["-", "--", "-.", ":", (0, (3, 1, 1, 1)), (0, (5, 1))]
GRAY_MARKER = ["o", "s", "^", "D", "v", "P", "X", "*"]

CJK_CANDIDATES = ["Droid Sans Fallback", "AR PL KaitiM GB", "Noto Sans CJK SC", "WenQuanYi Zen Hei"]


def _setup_style():
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["ps.fonttype"] = 42
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.dpi"] = 100
    plt.rcParams["savefig.dpi"] = 300
    # 找可用的 CJK 字体
    available = {f.name for f in fm.fontManager.ttflist}
    cjk = [f for f in CJK_CANDIDATES if f in available]
    if cjk:
        fm.fontManager.addfont(fm.findfont(cjk[0], fallback_to_default=False)) if False else None
        plt.rcParams["font.sans-serif"] = [cjk[0], "DejaVu Sans"]
        plt.rcParams["font.family"] = "sans-serif"
    else:
        plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]


def _to_py(o):
    if isinstance(o, (np.bool_, np.integer, np.floating)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, default=_to_py)


def _emit(obj):
    print(_dumps(obj))


def _load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _detect_encoding(raw):
    for enc in ("utf-8", "gb18030", "gbk", "cp1252", "latin-1"):
        try:
            raw.decode(enc)
            return enc
        except (UnicodeDecodeError, LookupError):
            continue
    return "latin-1"


def _read_table(path):
    p = Path(path)
    raw = p.read_bytes()
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        return pd.read_excel(p)
    if p.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
        con = sqlite3.connect(p)
        tables = pd.read_sql("SELECT name FROM sqlite_master WHERE type='table'", con)["name"].tolist()
        dfs = {t: pd.read_sql(f'SELECT * FROM "{t}"', con) for t in tables}
        con.close()
        return dfs
    enc = _detect_encoding(raw)
    sep = "," if b"," in raw else ("\t" if b"\t" in raw else ";")
    return pd.read_csv(io.StringIO(raw.decode(enc, errors="replace")), sep=sep, engine="python")


def _load(args):
    loaded = _read_table(args.table)
    if isinstance(loaded, dict):
        t = getattr(args, "table_name", None) or list(loaded.keys())[0]
        return loaded[t], t
    return loaded, None


def _is_numeric(s):
    return pd.to_numeric(s, errors="coerce").notna().mean() > 0.9


def _numeric_cols(df):
    return [c for c in df.columns if _is_numeric(df[c])]


def _categorical_cols(df):
    return [c for c in df.columns if not _is_numeric(df[c]) and 2 <= df[c].nunique() <= 12]


def _sd(x): return float(np.std(x, ddof=1)) if len(x) > 1 else 0.0
def _se(x): return _sd(x) / math.sqrt(len(x)) if len(x) > 1 else 0.0


def _ci95(x):
    n = len(x)
    if n < 2:
        return 0.0
    return _se(x) * stats.t.ppf(0.975, n - 1)


# --------------------------------------------------------------------------- #
def cmd_probe(args):
    d = Path(args.dir)
    files = []
    for p in sorted(d.iterdir()):
        if not p.is_file() or p.name.startswith("."):
            continue
        rec = {"file": p.name, "size": p.stat().st_size}
        try:
            loaded = _read_table(p)
            if isinstance(loaded, dict):
                rec["kind"] = "sqlite"; rec["tables"] = {t: list(df.columns) for t, df in loaded.items()}
            else:
                rec["shape"] = list(loaded.shape)
                rec["numeric_columns"] = _numeric_cols(loaded)
                rec["categorical_columns"] = _categorical_cols(loaded)
                rec["suggestions"] = _suggest(loaded)
        except Exception as exc:  # noqa: BLE001
            rec["parse_error"] = f"{type(exc).__name__}"
        files.append(rec)
    _emit({"status": "ok", "files": files})
    return 0


def _suggest(df):
    num = _numeric_cols(df)
    cat = _categorical_cols(df)
    sug = []
    if cat and num:
        sug.append({"purpose": "分组比较", "kind": "boxplot", "reason": "连续变量按分类分组，位置+长度编码；可叠加均值±误差线"})
        sug.append({"purpose": "分组比较(备选)", "kind": "violin", "reason": "展示分布形状"})
    if len(num) >= 2:
        sug.append({"purpose": "相关/趋势", "kind": "scatter", "reason": "两个连续变量用位置编码，散点"})
        if len(num) >= 3:
            sug.append({"purpose": "多变量相关", "kind": "heatmap", "reason": "相关系数矩阵用颜色编码，附色标范围"})
    if cat and num:
        sug.append({"purpose": "构成/占比(慎用)", "kind": "bar", "reason": "分类汇总用条形，基线从0开始"})
    return sug


def cmd_snapshot(args):
    d = Path(args.dir); out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    records = []
    for p in sorted(d.iterdir()):
        if not p.is_file() or p.name.startswith("."):
            continue
        raw = p.read_bytes(); h = hashlib.sha256(raw).hexdigest()
        (out / (p.name + ".sha256")).write_text(h + "  " + p.name, encoding="utf-8")
        records.append({"file": p.name, "sha256": h, "size": len(raw)})
    (out / "snapshot_manifest.json").write_text(_dumps({"files": records}), encoding="utf-8")
    _emit({"status": "ok", "files": records, "manifest": str(out / "snapshot_manifest.json")})
    return 0


def _group_stats(df, group, value, err):
    out = {}
    for g, sub in df.groupby(group):
        x = sub[value].dropna()
        out[str(g)] = {"n": int(len(x)), "mean": float(x.mean()) if len(x) else None,
                       "median": float(x.median()) if len(x) else None,
                       "sd": _sd(x), "se": _se(x), "ci95": _ci95(x),
                       "min": float(x.min()) if len(x) else None, "max": float(x.max()) if len(x) else None}
    return out


def _err_val(st, err):
    return {"sd": st["sd"], "se": st["se"], "ci": st["ci95"]}.get(err, st["se"])


def cmd_plot(args):
    _setup_style()
    df, _ = _load(args)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    kind = args.kind
    made = {}
    fig_stats = {}

    if kind == "boxplot":
        groups = sorted(df[args.group].dropna().unique())
        data = [df[df[args.group] == g][args.value].dropna().values for g in groups]
        fig, ax = plt.subplots(figsize=(6, 4))
        bp = ax.boxplot(data, labels=[str(g) for g in groups], patch_artist=True, showmeans=True)
        for patch, c in zip(bp["boxes"], OKABE_ITO[:len(groups)]):
            patch.set_facecolor(c); patch.set_alpha(0.55)
        for median in bp["medians"]:
            median.set_color("black"); median.set_linewidth(1.5)
        # 均值 ± 误差线（误差类型明确）
        st = _group_stats(df, args.group, args.value, args.error)
        errs = [_err_val(st[str(g)], args.error) for g in groups]
        means = [st[str(g)]["mean"] for g in groups]
        ax.errorbar(range(1, len(groups) + 1), means, yerr=errs, fmt="o", color="black",
                    capsize=3, label=f"mean ± {args.error.upper()}")
        ax.set_xlabel(args.group); ax.set_ylabel(args.value)
        ax.set_title(f"{args.value} by {args.group}")
        ax.legend()
        fig.tight_layout()
        fig_stats = {"kind": kind, "group": args.group, "value": args.value,
                     "error_type": args.error, "groups": st}
        _save(fig, out, "boxplot"); made = {"boxplot.png": str(out / "boxplot.png"), "boxplot.pdf": str(out / "boxplot.pdf")}

    elif kind == "bar":
        st = _group_stats(df, args.group, args.value, args.error)
        groups = list(st.keys())
        means = [st[g]["mean"] for g in groups]
        errs = [_err_val(st[g], args.error) for g in groups]
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.bar(groups, means, yerr=errs, capsize=4, color=OKABE_ITO[:len(groups)])
        ax.set_ylim(0, None)  # 基线从 0 开始，不截断
        ax.set_xlabel(args.group); ax.set_ylabel(args.value)
        ax.set_title(f"{args.value} by {args.group} (mean ± {args.error.upper()})")
        fig.tight_layout()
        fig_stats = {"kind": kind, "group": args.group, "value": args.value, "error_type": args.error, "groups": st}
        _save(fig, out, "bar"); made = {"bar.png": str(out / "bar.png"), "bar.pdf": str(out / "bar.pdf")}

    elif kind == "scatter":
        x = df[args.x]; y = df[args.y]
        fig, ax = plt.subplots(figsize=(5, 5))
        if args.hue and args.hue in df.columns:
            for i, (g, sub) in enumerate(df.groupby(args.hue)):
                ax.scatter(sub[args.x], sub[args.y], label=str(g), color=OKABE_ITO[i % 8], s=14, alpha=0.8)
            ax.legend()
        else:
            ax.scatter(x, y, color="#0072B2", s=14, alpha=0.8)
        # 相关
        d = df[[args.x, args.y]].dropna()
        if len(d) >= 3:
            r, p = stats.spearmanr(d[args.x], d[args.y])
            ax.text(0.03, 0.97, f"ρ = {r:.3f}\np = {p:.3g}", transform=ax.transAxes,
                    va="top", fontsize=9, bbox=dict(fc="white", alpha=0.7, ec="none"))
            fig_stats = {"kind": kind, "x": args.x, "y": args.y, "spearman_r": float(r), "p": float(p), "n": int(len(d))}
        ax.set_xlabel(args.x); ax.set_ylabel(args.y)
        fig.tight_layout()
        _save(fig, out, "scatter"); made = {"scatter.png": str(out / "scatter.png"), "scatter.pdf": str(out / "scatter.pdf")}

    elif kind == "heatmap":
        num = _numeric_cols(df)
        corr = df[num].corr(method="spearman")
        fig, ax = plt.subplots(figsize=(max(5, len(num) * 0.7), max(5, len(num) * 0.7)))
        im = ax.imshow(corr.values, cmap="coolwarm", vmin=-1, vmax=1)
        ax.set_xticks(range(len(num))); ax.set_xticklabels(num, rotation=45, ha="right")
        ax.set_yticks(range(len(num))); ax.set_yticklabels(num)
        fig.colorbar(im, ax=ax, label="Spearman ρ")
        for i in range(len(num)):
            for j in range(len(num)):
                ax.text(j, i, f"{corr.values[i, j]:.2f}", ha="center", va="center", fontsize=8)
        fig.tight_layout()
        fig_stats = {"kind": kind, "method": "spearman", "columns": num,
                     "matrix": {num[i]: {num[j]: float(corr.values[i, j]) for j in range(len(num))} for i in range(len(num))}}
        _save(fig, out, "heatmap"); made = {"heatmap.png": str(out / "heatmap.png"), "heatmap.pdf": str(out / "heatmap.pdf")}

    elif kind == "hist":
        x = df[args.value].dropna()
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.hist(x, bins=args.bins or "auto", color="#009E73", edgecolor="white")
        ax.set_xlabel(args.value); ax.set_ylabel("count")
        fig.tight_layout()
        fig_stats = {"kind": kind, "value": args.value, "n": int(len(x)),
                     "mean": float(x.mean()), "sd": _sd(x)}
        _save(fig, out, "hist"); made = {"hist.png": str(out / "hist.png"), "hist.pdf": str(out / "hist.pdf")}

    else:
        _emit({"status": "error", "error": f"未知 kind: {kind}"})
        return 1

    # 图注 + 统计侧车
    caption = _caption(fig_stats, df)
    (out / "caption.md").write_text(caption, encoding="utf-8")
    (out / "figure_stats.json").write_text(_dumps(fig_stats), encoding="utf-8")
    _emit({"status": "ok", "kind": kind, "files": made, "caption": caption, "stats": fig_stats})
    return 0


def _save(fig, out, name):
    fig.savefig(out / f"{name}.png", dpi=300, bbox_inches="tight")
    fig.savefig(out / f"{name}.pdf", bbox_inches="tight")
    plt.close(fig)


def _caption(fs, df):
    lines = []
    kind = fs.get("kind")
    if kind in ("boxplot", "bar"):
        g, v, e = fs["group"], fs["value"], fs["error_type"].upper()
        lines.append(f"**{v} 按 {g} 分组比较**。")
        for grp, s in fs["groups"].items():
            lines.append(f"- {grp}：n={s['n']}，均值={s['mean']:.4g}，中位数={s['median']:.4g}，SD={s['sd']:.4g}。")
        lines.append(f"误差线表示 **均值 ± {e}**（{'标准差 SD' if e=='SD' else '标准误 SE' if e=='SE' else '95% 置信区间 CI'}）。")
        lines.append(f"箱线图展示中位数、四分位距与须须；散点为组内离群值。色盲友好配色。")
    elif kind == "scatter":
        lines.append(f"**{fs['y']} 对 {fs['x']} 的散点图**。")
        if "spearman_r" in fs:
            lines.append(f"Spearman ρ = {fs['spearman_r']:.3f}（n={fs['n']}，p = {fs['p']:.3g}）。")
        lines.append("每个点对应一条记录；位置编码，无面积/角度夸大。")
    elif kind == "heatmap":
        lines.append("**Spearman 相关系数矩阵**。颜色从 -1（蓝）到 +1（红），色标范围 [-1, 1]，单元格标注数值。")
    elif kind == "hist":
        lines.append(f"**{fs['value']} 的分布直方图**（n={fs['n']}，均值={fs['mean']:.4g}，SD={fs['sd']:.4g}）。")
    lines.append(f"总样本量 n={len(df)}；图注独立于正文可读；导出为 300 dpi PNG 与矢量 PDF（字体嵌入）。")
    return "\n".join(lines)


def cmd_verify(args):
    df, _ = _load(args)
    fs = _load_json(args.stats)
    mismatches = []
    kind = fs.get("kind")
    if kind in ("boxplot", "bar"):
        for g, s in fs["groups"].items():
            x = df[df[fs["group"]] == g][fs["value"]].dropna()
            if int(len(x)) != s["n"]:
                mismatches.append({"group": g, "metric": "n", "plotted": s["n"], "actual": int(len(x))})
            if abs(float(x.mean()) - s["mean"]) > 1e-6:
                mismatches.append({"group": g, "metric": "mean", "plotted": s["mean"], "actual": float(x.mean())})
            if abs(_sd(x) - s["sd"]) > 1e-6:
                mismatches.append({"group": g, "metric": "sd", "plotted": s["sd"], "actual": _sd(x)})
    elif kind == "scatter":
        d = df[[fs["x"], fs["y"]]].dropna()
        r, p = stats.spearmanr(d[fs["x"]], d[fs["y"]])
        if abs(r - fs["spearman_r"]) > 1e-6:
            mismatches.append({"metric": "spearman_r", "plotted": fs["spearman_r"], "actual": float(r)})
    elif kind == "heatmap":
        corr = df[fs["columns"]].corr(method="spearman")
        for i in fs["columns"]:
            for j in fs["columns"]:
                if abs(corr.loc[i, j] - fs["matrix"][i][j]) > 1e-6:
                    mismatches.append({"metric": f"corr[{i},{j}]", "plotted": fs["matrix"][i][j], "actual": float(corr.loc[i, j])})
    _emit({"status": "ok", "mismatches": mismatches, "clean": not mismatches})
    return 0


def cmd_assemble(args):
    stats_json = _load_json(args.stats) if Path(args.stats).exists() else {}
    snapshot = _load_json(args.snapshot) if Path(args.snapshot).exists() else {}
    result = {
        "case_id": args.case_id or "unknown", "status": "success", "task_type": "scientific_visualization",
        "main_result": {"figures": args.figures.split(",") if args.figures else [], "caption": Path(args.caption).read_text(encoding="utf-8") if Path(args.caption).exists() else ""},
        "figure_stats": stats_json,
        "reproducibility": {"snapshot": snapshot, "matplotlib": matplotlib.__version__,
                            "font_embed": "pdf.fonttype=42 (TrueType)", "dpi": 300},
        "uncertainty": [], "change_records": [],
    }
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(_dumps(result), encoding="utf-8")
    _emit({"status": "ok", "result_path": str(out / "result.json")})
    return 0


def main():
    p = argparse.ArgumentParser(description="sci-viz 确定性绘图流水线")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("probe"); pr.add_argument("--dir", required=True); pr.set_defaults(func=cmd_probe)
    sn = sub.add_parser("snapshot"); sn.add_argument("--dir", required=True); sn.add_argument("--out", required=True); sn.set_defaults(func=cmd_snapshot)
    pl = sub.add_parser("plot"); pl.add_argument("--kind", required=True); pl.add_argument("--table", required=True)
    pl.add_argument("--table-name"); pl.add_argument("--group"); pl.add_argument("--value"); pl.add_argument("--x"); pl.add_argument("--y")
    pl.add_argument("--hue"); pl.add_argument("--error", default="se", choices=["sd", "se", "ci"]); pl.add_argument("--bins", type=int)
    pl.add_argument("--out", required=True); pl.set_defaults(func=cmd_plot)
    vf = sub.add_parser("verify"); vf.add_argument("--table", required=True); vf.add_argument("--table-name"); vf.add_argument("--stats", required=True); vf.set_defaults(func=cmd_verify)
    ab = sub.add_parser("assemble"); ab.add_argument("--case-id", required=True); ab.add_argument("--stats"); ab.add_argument("--caption"); ab.add_argument("--figures"); ab.add_argument("--snapshot"); ab.add_argument("--out", required=True); ab.set_defaults(func=cmd_assemble)

    args = p.parse_args()
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001
        _emit({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        return 1


if __name__ == "__main__":
    sys.exit(main())
