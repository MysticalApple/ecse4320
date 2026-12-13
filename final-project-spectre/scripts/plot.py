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

MITS = ["fence", "stt", "retpoline", "retpoline+rsb"]
MIT_LABEL = {"base": "Baseline", "fence": "Fence (M1)", "stt": "STT (M2)",
             "retpoline": "Retpoline (P2)",
             "retpoline+rsb": "Retpoline+RSB (P2)"}
MIT_COLOR = dict(zip(MITS, PALETTE))
MIT_COLOR["base"] = NEUTRAL
MIT_HATCH = dict(zip(["base"] + MITS, HATCH))
BPS = ["local", "tournament", "ltage"]
BP_LABEL = {"local": "Local (bimodal)", "tournament": "Tournament",
            "ltage": "LTAGE"}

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


def mitigation(r):
    if r.restrict_indirect and r.restrict_returns:
        return "retpoline+rsb"
    if r.restrict_indirect:
        return "retpoline"
    return {"Unsafe": "base", "Fence": "fence", "STT": "stt"}[r.spec_load]


def load():
    df = pd.read_csv(CSV)
    df["mit"] = df.apply(mitigation, axis=1)
    df["flush_us"] = df["flush"].map(
        lambda s: float(s.rstrip("nsu")) / (1e3 if s.endswith("ns") else 1))
    # Slowdown relative to the matching unmitigated run (same bench, bp,
    # ROB, depth; no load gating, no flush, no target restriction).
    key = ["bench", "bp", "rob", "frontend_depth"]
    base = df[(df.mit == "base") & (df.flush_us == 0)].set_index(key)
    j = df.join(base[["ipc", "mispredicts_pki"]], on=key, rsuffix="_base")
    df["slowdown"] = (j["ipc_base"] / j["ipc"] - 1) * 100
    df["ipc_norm"] = j["ipc"] / j["ipc_base"]
    return df


def geomean_slowdown(s):
    ratios = 1 + s.dropna() / 100
    return (np.exp(np.log(ratios).mean()) - 1) * 100 if len(ratios) else np.nan


def default(df):
    """Rows of the default microarchitecture (LTAGE, ROB 192, depth 1)."""
    return df[(df.bp == "ltage") & (df.rob == 192) & (df.frontend_depth == 1)
              & (df.flush_us == 0) & (df.bench != "spec_v1")]


def grouped_bars(ax, groups, series, values, colors, hatches, labels):
    """values[s][g] -> bar; groups along x, one bar per series."""
    n = len(series)
    width = 0.8 / n
    x = np.arange(len(groups))
    for i, s in enumerate(series):
        ax.bar(x + (i - (n - 1) / 2) * width, [values[s].get(g, np.nan)
               for g in groups], width * 0.92, color=colors[s],
               hatch=hatches[s], edgecolor="white", linewidth=0,
               label=labels[s])
    ax.set_xticks(x)
    ax.set_xticklabels(groups, rotation=30, ha="right")
    ax.grid(axis="x", visible=False)


# ----------------------------------------------------------------- figures
def fig_predictors(df):
    d = df[(df.mit == "base") & (df.flush_us == 0) & (df.rob == 192)
           & (df.frontend_depth == 1) & (df.bench != "spec_v1")]
    if d.bp.nunique() < 2:
        return print("skip fig_predictors (run --exp predictors)")
    benches = sorted(d.bench.unique())
    fig, axs = plt.subplots(2, 1, figsize=(COL, 3.6), sharex=True)
    colors = dict(zip(BPS, PALETTE))
    hatches = dict(zip(BPS, HATCH))
    for ax, metric, ylabel in [(axs[0], "mispredicts_pki", "Branch MPKI"),
                               (axs[1], "ipc", "IPC")]:
        vals = {bp: d[d.bp == bp].set_index("bench")[metric].to_dict()
                for bp in BPS}
        grouped_bars(ax, benches, BPS, vals, colors, hatches, BP_LABEL)
        ax.set_ylabel(ylabel)
    axs[0].legend(ncol=3, loc="lower left", bbox_to_anchor=(0, 1.0))
    fig.suptitle("Baseline predictor comparison (no mitigation)", y=1.03)
    save(fig, "fig_predictors.pdf")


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
    fig, ax = plt.subplots(figsize=(WIDE, 2.4))
    grouped_bars(ax, benches + ["geomean"], present, vals, MIT_COLOR,
                 MIT_HATCH, MIT_LABEL)
    ax.axhline(0, color="#666666", linewidth=0.8)
    ax.set_ylabel("Slowdown vs. baseline (%)")
    ax.legend(ncol=len(present), loc="lower left", bbox_to_anchor=(0, 1.0))
    fig.suptitle("Performance cost of each mitigation (LTAGE, ROB 192)",
                 y=1.06)
    save(fig, "fig_overhead.pdf")


def fig_slowdown_vs_mpki(df):
    d = default(df)
    base = d[d.mit == "base"].set_index("bench")
    present = [m for m in ("fence", "stt") if m in set(d.mit)]
    if not present or base.empty:
        return print("skip fig_slowdown_vs_mpki (run --exp mitigations)")
    fig, axs = plt.subplots(1, 2, figsize=(WIDE, 2.4), sharey=True)
    for ax, (xcol, xlabel) in zip(axs, [
            ("mispredicts_pki", "Baseline branch MPKI"),
            ("spec_loads_issued_pki",
             "Baseline speculative loads issued PKI")]):
        for i, m in enumerate(present):
            s = d[d.mit == m].set_index("bench")
            x = base.loc[s.index, xcol]
            ax.scatter(x, s.slowdown, s=28, color=MIT_COLOR[m],
                       marker=MARKERS[i], label=MIT_LABEL[m],
                       edgecolor="white", linewidth=1)
            if m == present[0]:
                for b in s.index:
                    ax.annotate(b, (x[b], s.slowdown[b]), fontsize=6,
                                color="#666666", xytext=(3, 3),
                                textcoords="offset points")
        ax.set_xlabel(xlabel)
    axs[0].set_ylabel("Slowdown vs. baseline (%)")
    axs[0].legend(loc="upper left")
    fig.suptitle("Does workload behaviour predict load-gating cost?", y=1.02)
    save(fig, "fig_slowdown_vs_mpki.pdf")


def fig_flush(df):
    d = df[(df.mit == "base") & (df.rob == 192) & (df.frontend_depth == 1)
           & (df.bench != "spec_v1")]
    bps = [bp for bp in ("tournament", "ltage")
           if (d[d.bp == bp].flush_us > 0).any()]
    if not bps:
        return print("skip fig_flush (run --exp flush)")
    benches = sorted(d.bench.unique())
    fig, axs = plt.subplots(2, len(bps), figsize=(WIDE, 4.2), sharex=True,
                            squeeze=False)
    for c, bp in enumerate(bps):
        s = d[(d.bp == bp) & (d.flush_us > 0)]
        for i, b in enumerate(benches):
            t = s[s.bench == b].sort_values("flush_us")
            if t.empty:
                continue
            kw = dict(color=PALETTE[i % 8], marker=MARKERS[i % 8], label=b)
            axs[0, c].plot(t.flush_us, t.mispredicts_pki, **kw)
            axs[1, c].plot(t.flush_us, t.slowdown, **kw)
            # baseline (never flushed) MPKI as a faint reference
            b0 = d[(d.bp == bp) & (d.bench == b) & (d.flush_us == 0)]
            if not b0.empty:
                axs[0, c].axhline(b0.mispredicts_pki.iloc[0],
                                  color=PALETTE[i % 8], linewidth=0.6,
                                  linestyle=":", alpha=0.8)
        axs[0, c].set_title(f"{BP_LABEL[bp]} (dotted: never flushed)")
        axs[1, c].set_xlabel("Predictor flush period (µs, log scale)")
        for r in (0, 1):
            axs[r, c].set_xscale("log")
    axs[0, 0].set_ylabel("Branch MPKI")
    axs[1, 0].set_ylabel("Slowdown vs. no flush (%)")
    h, l = axs[0, 0].get_legend_handles_labels()
    fig.legend(h, l, ncol=len(benches), loc="upper center",
               bbox_to_anchor=(0.5, 0.0))
    save(fig, "fig_flush_sweep.pdf")


def _sensitivity(df, col, xlabel, title, name, fixed):
    d = df[(df.bp == "ltage") & (df.flush_us == 0) & (df.bench != "spec_v1")
           & (df.restrict_indirect == 0)]
    for k, v in fixed.items():
        d = d[d[k] == v]
    if d[col].nunique() < 2:
        return print(f"skip {name}")
    benches = sorted(d.bench.unique())
    fig, axs = plt.subplots(1, len(benches), figsize=(WIDE, 2.2),
                            sharey=True, squeeze=False)
    for ax, b in zip(axs[0], benches):
        for i, m in enumerate(("fence", "stt")):
            t = d[(d.bench == b) & (d.mit == m)].sort_values(col)
            ax.plot(t[col], t.slowdown, color=MIT_COLOR[m],
                    marker=MARKERS[i], label=MIT_LABEL[m])
        ax.set_title(b)
        ax.set_xlabel(xlabel)
        ax.set_xticks(sorted(d[col].unique()))
    axs[0, 0].set_ylabel("Slowdown vs. baseline (%)")
    axs[0, 0].legend(loc="upper left")
    fig.suptitle(title, y=1.04)
    save(fig, name)


def fig_rob(df):
    _sensitivity(df, "rob", "ROB entries",
                 "Load-gating cost vs. instruction-window size",
                 "fig_rob_sensitivity.pdf", {"frontend_depth": 1})


def fig_depth(df):
    _sensitivity(df, "frontend_depth", "Front-end stage delay (cycles)",
                 "Load-gating cost vs. front-end depth "
                 "(misprediction penalty)",
                 "fig_depth_sensitivity.pdf", {"rob": 192})


def fig_attribution(df):
    d = default(df)
    present = [m for m in ["base"] + MITS if m in set(d.mit)]
    if len(present) < 2:
        return print("skip fig_attribution (run --exp mitigations)")
    benches = sorted(d.bench.unique())
    panels = [("mispredicts_pki", "Branch MPKI"),
              ("l1d_misses_pki", "L1D MPKI"),
              ("gated_loads_pki", "Gated loads PKI")]
    fig, axs = plt.subplots(3, 1, figsize=(WIDE, 5.0), sharex=True)
    for ax, (metric, ylabel) in zip(axs, panels):
        vals = {m: d[d.mit == m].set_index("bench")[metric].to_dict()
                for m in present}
        grouped_bars(ax, benches, present, vals, MIT_COLOR, MIT_HATCH,
                     MIT_LABEL)
        ax.set_ylabel(ylabel)
    axs[0].legend(ncol=len(present), loc="lower left",
                  bbox_to_anchor=(0, 1.0))
    fig.suptitle("Branch MPKI, L1D MPKI and gated loads per mitigation",
                 y=1.0)
    save(fig, "fig_attribution.pdf")


def fig_security(df):
    v = df[df.bench == "spec_v1"].set_index("spec_load")
    d = default(df)
    if v.empty and d.empty:
        return print("skip fig_security")
    fig, axs = plt.subplots(1, 2, figsize=(WIDE, 2.4))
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
                     {m: MIT_LABEL[mode_mit[m]] for m in modes})
        axs[0].set_xticklabels([lab for _, lab in counters], rotation=0,
                               ha="center")
        axs[0].set_yscale("symlog", linthresh=1)
        axs[0].set_ylabel("Count in ROI (symlog)")
        axs[0].set_title("Spectre-v1-shaped kernel (spec_v1)")
    present = [m for m in ("base", "fence", "stt") if m in set(d.mit)]
    if present:
        benches = sorted(d.bench.unique())
        vals = {m: d[d.mit == m].set_index("bench")[
            "squashed_tainted_loads_pki"].to_dict() for m in present}
        grouped_bars(axs[1], benches, present, vals, MIT_COLOR, MIT_HATCH,
                     MIT_LABEL)
        axs[1].set_ylabel("Squashed tainted loads PKI")
        axs[1].set_title("Transient dependent-load footprint, Embench")
        axs[1].legend(loc="upper right")
    save(fig, "fig_security.pdf")


def fig_cost_benefit(df):
    d = default(df)
    present = [m for m in ["base"] + MITS if m in set(d.mit)]
    if len(present) < 2:
        return print("skip fig_cost_benefit")
    fig, ax = plt.subplots(figsize=(COL, 2.6))
    for i, m in enumerate(present):
        s = d[d.mit == m]
        x = 0.0 if m == "base" else geomean_slowdown(s.slowdown)
        y = s.squashed_tainted_loads_pki.mean()
        ax.scatter(x, y, s=40, color=MIT_COLOR[m], marker=MARKERS[i],
                   edgecolor="white", linewidth=1, zorder=3)
        # alternate labels above/below so points on y=0 don't collide
        ax.annotate(MIT_LABEL[m], (x, y), fontsize=7,
                    xytext=(5, 4 if i % 2 == 0 else -10),
                    textcoords="offset points")
    ax.set_xlabel("Geomean slowdown (%)")
    ax.set_ylabel("Mean squashed tainted loads PKI")
    ax.set_title("Cost vs. residual Spectre-v1 footprint")
    ax.text(0.99, 0.97, "y-axis measures load (v1) leakage only;\n"
            "P2 targets v2 and leaves it unchanged",
            transform=ax.transAxes, ha="right", va="top", fontsize=6,
            color="#666666")
    save(fig, "fig_cost_benefit.pdf")


def summary_table(df):
    d = default(df)
    present = [m for m in MITS if m in set(d.mit)]
    if not present:
        return
    t = d[d.mit.isin(present)].pivot(index="bench", columns="mit",
                                     values="slowdown")[present]
    t.loc["geomean"] = [geomean_slowdown(d[d.mit == m].slowdown)
                        for m in present]
    lines = [r"\begin{tabular}{l" + "r" * len(present) + "}", r"\toprule",
             "Benchmark & " + " & ".join(MIT_LABEL[m] for m in present)
             + r" \\", r"\midrule"]
    for b, row in t.iterrows():
        if b == "geomean":
            lines.append(r"\midrule")
        lines.append(b + " & " + " & ".join(f"{v:.1f}" for v in row) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    path = os.path.join(FIG, "summary.tex")
    with open(path, "w") as f:
        f.write("% Slowdown (%) vs. unmitigated baseline; "
                "needs \\usepackage{booktabs}\n" + "\n".join(lines) + "\n")
    print("wrote", os.path.relpath(path, ROOT))


def main():
    os.makedirs(FIG, exist_ok=True)
    df = load()
    for f in (fig_predictors, fig_overhead, fig_slowdown_vs_mpki, fig_flush,
              fig_rob, fig_depth, fig_attribution, fig_security,
              fig_cost_benefit, summary_table):
        f(df)


if __name__ == "__main__":
    main()
