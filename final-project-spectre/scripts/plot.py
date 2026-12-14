#!/usr/bin/env python3
"""Make the report figures (PDF) and a LaTeX summary table from
data/results.csv.

    scripts/plot.py                 # -> figures/*.pdf, figures/summary.tex

Each figure is skipped (with a note) if its experiment has not been run.
"""

import os

import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, "data", "results.csv")
FIG = os.path.join(ROOT, "figures")

# Validated categorical palette, assigned in fixed order (never cycled).
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17",
           "#6a4ce2", "#ec4647"]
NEUTRAL = "#8c8c8c"        # the unmitigated baseline is a reference, not a series
HATCH = ["", "//", "..", "xx", "\\\\", "++", "oo", "--"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]

MITS = ["fence", "stt"]
MIT_LABEL = {"base": "Baseline", "fence": "Fence (M1)", "stt": "STT (M2)"}
MIT_COLOR = dict(zip(MITS, PALETTE))
MIT_COLOR["base"] = NEUTRAL
MIT_HATCH = dict(zip(["base"] + MITS, HATCH))

plt.rcParams.update({
    "pdf.fonttype": 42,              # embed TrueType: selectable text in LaTeX
    "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
    "legend.fontsize": 7, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#666666", "axes.labelcolor": "#191919",
    "xtick.color": "#666666", "ytick.color": "#666666",
    "axes.grid": True, "axes.axisbelow": True,
    "grid.color": "#e6e6e6", "grid.linewidth": 0.6,
    "lines.linewidth": 1.6, "lines.markersize": 4,
    "legend.frameon": False, "hatch.linewidth": 0.6,
    "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
})
COL = 3.4    # single LaTeX column width (in)
WIDE = 7.0   # full text width (in)


def save(fig, name):
    path = os.path.join(FIG, name)
    fig.savefig(path)
    plt.close(fig)
    print("wrote", os.path.relpath(path, ROOT))


def load():
    df = pd.read_csv(CSV)
    df["mit"] = df.spec_load.map({"Unsafe": "base", "Fence": "fence",
                                  "STT": "stt"})
    # Slowdown relative to the matching unmitigated run (same bench, ROB,
    # L1D size).
    key = ["bench", "rob", "l1d_kib"]
    base = df[df.mit == "base"].set_index(key)
    j = df.join(base[["ipc"]], on=key, rsuffix="_base")
    df["slowdown"] = (j["ipc_base"] / j["ipc"] - 1) * 100
    df["ipc_norm"] = j["ipc"] / j["ipc_base"]
    return df


def geomean_slowdown(s):
    ratios = 1 + s.dropna() / 100
    return (np.exp(np.log(ratios).mean()) - 1) * 100 if len(ratios) else np.nan


def default(df):
    """Embench rows of the default microarchitecture (ROB 192, 32 KiB L1D)."""
    return df[(df.rob == 192) & (df.l1d_kib == 32)
              & (df.bench != "spec_v1")]


def grouped_bars(ax, groups, series, values, colors, hatches, labels,
                 value_labels=False, zero_marks=False):
    """values[s][g] -> bar; groups along x, one bar per series.

    value_labels writes each bar's value above it; zero_marks writes "0"
    where a bar is exactly zero, so a measured zero is distinguishable from
    a missing run (which draws nothing)."""
    n = len(series)
    width = 0.8 / n
    x = np.arange(len(groups))
    for i, s in enumerate(series):
        xs = x + (i - (n - 1) / 2) * width
        ys = [values[s].get(g, np.nan) for g in groups]
        ax.bar(xs, ys, width * 0.92, color=colors[s], hatch=hatches[s],
               edgecolor="white", linewidth=0, label=labels[s])
        for xi, y in zip(xs, ys):
            if np.isnan(y):
                continue
            if zero_marks and y == 0:
                ax.annotate("0", (xi, 0), xytext=(0, 1.5),
                            textcoords="offset points", ha="center",
                            va="bottom", fontsize=5.5, color="#666666")
            elif value_labels:
                txt = f"{y:.0f}".replace("-0", "0") if abs(y) < 0.5 \
                    else f"{y:.0f}"
                ax.annotate(txt, (xi, max(y, 0)), xytext=(0, 1.5),
                            textcoords="offset points", ha="center",
                            va="bottom", fontsize=5.5, color="#191919")
    ax.set_xticks(x)
    ax.set_xticklabels(groups, rotation=30, ha="right")
    ax.grid(axis="x", visible=False)


def legend_above(ax_or_fig, handles=None, labels=None, ncol=3, y=1.0):
    """Legend in a row above the plot area, never on top of data."""
    kw = dict(ncol=ncol, loc="lower left", bbox_to_anchor=(0, y),
              borderaxespad=0.2)
    if handles is None:
        return ax_or_fig.legend(**kw)
    return ax_or_fig.legend(handles, labels, **kw)


# ----------------------------------------------------------------- figures
def fig_overhead(df):
    d = default(df)
    present = [m for m in MITS if m in set(d.mit)]
    if not present:
        return print("skip fig_overhead (run --exp mitigations)")
    benches = sorted(d.bench.unique())
    vals = {m: d[d.mit == m].set_index("bench")["slowdown"].to_dict()
            for m in present}
    for m in present:
        vals[m]["geomean"] = geomean_slowdown(d[d.mit == m].slowdown)
    fig, ax = plt.subplots(figsize=(WIDE, 2.3))
    grouped_bars(ax, benches + ["geomean"], present, vals, MIT_COLOR,
                 MIT_HATCH, MIT_LABEL, value_labels=True, zero_marks=True)
    ax.axvline(len(benches) - 0.5, color="#b3b3b3", linewidth=0.8,
               linestyle=":")
    ax.axhline(0, color="#666666", linewidth=0.8)
    ax.set_ylabel("Slowdown vs. unmitigated (%)")
    ax.margins(y=0.12)
    legend_above(ax, ncol=len(present))
    save(fig, "fig_overhead.pdf")


def fig_attribution(df):
    """Why does a policy cost what it does: how many loads it holds back,
    and for how long each one waits."""
    d = default(df).copy()
    present = [m for m in MITS if m in set(d.mit)]
    if not present:
        return print("skip fig_attribution (run --exp mitigations)")
    d.loc[d.gated_loads == 0, "avg_gate_cycles"] = np.nan   # nothing held
    benches = sorted(d.bench.unique())
    panels = [("gated_loads_pki", "Gated loads PKI", True),
              ("avg_gate_cycles", "Mean cycles held\nper gated load", False)]
    fig, axs = plt.subplots(1, 2, figsize=(WIDE, 2.3))
    for ax, (metric, ylabel, zeros) in zip(axs, panels):
        vals = {m: d[d.mit == m].set_index("bench")[metric].to_dict()
                for m in present}
        grouped_bars(ax, benches, present, vals, MIT_COLOR, MIT_HATCH,
                     MIT_LABEL, zero_marks=zeros)
        ax.set_ylabel(ylabel)
    axs[1].text(0.99, 0.97, "no bar: no load was held",
                transform=axs[1].transAxes, ha="right", va="top",
                fontsize=6, color="#666666")
    legend_above(axs[0], ncol=len(present))
    save(fig, "fig_attribution.pdf")


def _label_points(ax, xs, ys, names):
    """Annotate points with names. Points within ~3% of the axis span share
    one label. Each label tries six positions around its point and keeps the
    one that covers the fewest other points and already-placed labels, so
    clustered points stay legible. Call after setting the axis limits."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    spx, spy = (np.ptp(xs) or 1), (np.ptp(ys) or 1)
    groups = []                                   # [x, y, [names]]
    for x, y, n in sorted(zip(xs, ys, names)):
        for g in groups:
            if abs(g[0] - x) <= 0.03 * spx and abs(g[1] - y) <= 0.03 * spy:
                g[2].append(n)
                break
        else:
            groups.append([x, y, [n]])
    ax.autoscale_view()
    pts = ax.transData.transform(np.column_stack([xs, ys]))
    frame = ax.get_window_extent()
    spots = [(4, 2, "left", "bottom"), (4, -2, "left", "top"),
             (-4, 2, "right", "bottom"), (-4, -2, "right", "top"),
             (0, 5, "center", "bottom"), (0, -5, "center", "top")]
    placed = []
    for x, y, ns in groups:
        best = None
        for dx, dy, ha, va in spots:
            t = ax.annotate(", ".join(ns), (x, y), xytext=(dx, dy),
                            textcoords="offset points", ha=ha, va=va,
                            fontsize=6, color="#666666")
            bb = t.get_window_extent().expanded(1.04, 1.15)
            cost = (sum(bb.contains(px, py) for px, py in pts)
                    + sum(bb.overlaps(o) for o in placed)
                    + 2 * (not frame.contains(bb.x0, bb.y0)
                           or not frame.contains(bb.x1, bb.y1)))
            if best is None or cost < best[0]:
                if best:
                    best[1].remove()
                best = (cost, t, bb)
            else:
                t.remove()
        placed.append(best[2])


def fig_slowdown_vs_exposure(df):
    """Each policy's cost against the baseline count of the loads it would
    hold: all speculative loads for Fence, tainted loads for STT."""
    d = default(df)
    base = d[d.mit == "base"].set_index("bench")
    panels = [(m, x, lab) for m, x, lab in [
        ("fence", "spec_loads_issued_pki",
         "Unmitigated: speculative loads issued PKI"),
        ("stt", "tainted_loads_issued_pki",
         "Unmitigated: tainted loads issued PKI")] if m in set(d.mit)]
    if not panels or base.empty:
        return print("skip fig_slowdown_vs_exposure (run --exp mitigations)")
    fig, axs = plt.subplots(1, len(panels), figsize=(WIDE, 2.5),
                            squeeze=False)
    for ax, (m, xcol, xlabel) in zip(axs[0], panels):
        s = d[d.mit == m].set_index("bench")
        x = base.loc[s.index, xcol]
        ax.scatter(x, s.slowdown, s=30, color=MIT_COLOR[m],
                   marker=MARKERS[MITS.index(m)], edgecolor="white",
                   linewidth=1, zorder=3)
        ax.set_xlabel(xlabel)
        ax.set_ylabel("Slowdown vs. unmitigated (%)")
        ax.set_title(MIT_LABEL[m])
        ax.margins(x=0.15, y=0.12)
        _label_points(ax, x.values, s.slowdown.values, list(s.index))
    save(fig, "fig_slowdown_vs_exposure.pdf")


def _sensitivity(df, col, xlabel, name, fixed, extra_rows=()):
    """One column per policy, one line per swept benchmark; rows are
    slowdown, mean hold time, and any extra_rows [(metric, ylabel)].
    The x axis is log2, since both swept parameters double."""
    d = df[df.bench != "spec_v1"].copy()
    for k, v in fixed.items():
        d = d[d[k] == v]
    # only benchmarks that were actually swept over `col`
    benches = sorted(b for b in d.bench.unique()
                     if d[d.bench == b][col].nunique() >= 2)
    present = [m for m in MITS if m in set(d.mit)]
    if not benches or not present:
        return print(f"skip {name}")
    d = d[d.bench.isin(benches)]
    d.loc[d.gated_loads == 0, "avg_gate_cycles"] = np.nan
    rows = [("slowdown", "Slowdown vs.\nunmitigated (%)"),
            ("avg_gate_cycles", "Mean cycles held\nper gated load"),
            *extra_rows]
    fig, axs = plt.subplots(len(rows), len(present),
                            figsize=(WIDE, 1.8 * len(rows)),
                            sharex=True, squeeze=False)
    # benchmarks take palette slots after the two policy colours, so a
    # colour never means both a policy and a benchmark
    for c, m in enumerate(present):
        for r, (metric, ylabel) in enumerate(rows):
            ax = axs[r, c]
            for i, b in enumerate(benches):
                t = d[(d.bench == b) & (d.mit == m)].sort_values(col)
                ax.plot(t[col], t[metric], color=PALETTE[2 + i % 6],
                        marker=MARKERS[i % 8], label=b)
            ax.set_ylim(bottom=0)
            if c == 0:
                ax.set_ylabel(ylabel)
        axs[0, c].set_title(MIT_LABEL[m])
        axs[-1, c].set_xlabel(xlabel)
        axs[-1, c].set_xscale("log", base=2)
        ticks = sorted(d[col].unique())
        axs[-1, c].set_xticks(ticks, [f"{t:g}" for t in ticks])
        axs[-1, c].minorticks_off()
    h, l = axs[0, 0].get_legend_handles_labels()
    fig.legend(h, l, ncol=len(benches), loc="lower center",
               bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout()
    save(fig, name)


def fig_rob(df):
    _sensitivity(df, "rob", "ROB entries (log scale)",
                 "fig_rob_sensitivity.pdf", {"l1d_kib": 32})


def fig_l1d(df):
    # The extra row shows that shrinking the L1D really does cause misses
    # (at 32 KiB, Embench has essentially none).
    _sensitivity(df, "l1d_kib", "L1D capacity (KiB, log scale)",
                 "fig_l1d_sensitivity.pdf", {"rob": 192},
                 extra_rows=[("l1d_misses_pki", "L1D misses PKI")])


def fig_security(df):
    v = df[df.bench == "spec_v1"].set_index("spec_load")
    d = default(df)
    if v.empty and d.empty:
        return print("skip fig_security")
    fig, axs = plt.subplots(1, 2, figsize=(WIDE, 2.5))
    modes = [m for m in ("Unsafe", "Fence", "STT") if m in v.index]
    mode_mit = {"Unsafe": "base", "Fence": "fence", "STT": "stt"}
    counters = [("spec_loads_issued", "Spec. loads\nissued"),
                ("tainted_loads_issued", "Tainted loads\nissued"),
                ("squashed_spec_loads", "Squashed\nspec. loads"),
                ("squashed_tainted_loads", "Squashed\ntainted loads")]
    if modes:
        vals = {m: {lab: v.loc[m, c] for c, lab in counters} for m in modes}
        grouped_bars(axs[0], [lab for _, lab in counters], modes, vals,
                     {m: MIT_COLOR[mode_mit[m]] for m in modes},
                     {m: MIT_HATCH[mode_mit[m]] for m in modes},
                     {m: MIT_LABEL[mode_mit[m]] for m in modes},
                     zero_marks=True)
        axs[0].set_xticklabels([lab for _, lab in counters], rotation=0,
                               ha="center")
        axs[0].set_yscale("symlog", linthresh=1)
        axs[0].set_ylim(bottom=0)
        axs[0].set_ylabel("Count in ROI (symlog)")
        axs[0].set_title("Spectre-v1-shaped kernel (spec_v1)", pad=16)
        legend_above(axs[0], ncol=len(modes), y=1.0)
    b = d[d.mit == "base"].set_index("bench").sort_index()
    if not b.empty:
        series = {"issued": "Tainted loads issued",
                  "squashed": "…of which squashed (transient)"}
        vals = {"issued": b.tainted_loads_issued_pki.to_dict(),
                "squashed": b.squashed_tainted_loads_pki.to_dict()}
        grouped_bars(axs[1], list(b.index), list(series), vals,
                     {"issued": NEUTRAL, "squashed": "#4d4d4d"},
                     {"issued": "", "squashed": "//"}, series,
                     zero_marks=True)
        axs[1].set_yscale("symlog", linthresh=0.01)
        axs[1].set_ylim(bottom=0)
        axs[1].set_ylabel("Per kilo-instruction (symlog)")
        axs[1].set_title("Embench exposure without mitigation "
                         "(Fence, STT: 0 everywhere)", pad=16)
        legend_above(axs[1], ncol=2, y=1.0)
    fig.tight_layout()
    save(fig, "fig_security.pdf")


def summary_table(df):
    d = default(df)
    present = [m for m in MITS if m in set(d.mit)]
    if not present:
        return
    t = d[d.mit.isin(present)].pivot(index="bench", columns="mit",
                                     values="slowdown")[present]
    t.insert(0, "ipc", d[d.mit == "base"].set_index("bench").ipc)
    t.loc["geomean"] = ([np.exp(np.log(t.ipc.dropna()).mean())]
                        + [geomean_slowdown(d[d.mit == m].slowdown)
                           for m in present])
    lines = [r"\begin{tabular}{lr" + "r" * len(present) + "}", r"\toprule",
             "Benchmark & Unmitigated IPC & "
             + " & ".join(MIT_LABEL[m] + r" (\%)" for m in present)
             + r" \\", r"\midrule"]
    for b, row in t.iterrows():
        if b == "geomean":
            lines.append(r"\midrule")
        cells = [f"{row.ipc:.2f}"] + [f"{row[m]:.1f}" for m in present]
        lines.append(b + " & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    path = os.path.join(FIG, "summary.tex")
    with open(path, "w") as f:
        f.write("% Slowdown (%) vs. unmitigated baseline; "
                "needs \\usepackage{booktabs}\n" + "\n".join(lines) + "\n")
    print("wrote", os.path.relpath(path, ROOT))


def main():
    os.makedirs(FIG, exist_ok=True)
    df = load()
    for f in (fig_security, fig_overhead, fig_attribution,
              fig_slowdown_vs_exposure, fig_rob, fig_l1d, summary_table):
        f(df)


if __name__ == "__main__":
    main()
