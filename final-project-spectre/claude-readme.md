# Performance cost of Spectre-v1 load-gating mitigations (gem5 v26.0, x86 O3)

This repository adds two hardware Spectre-v1 mitigations to gem5's
out-of-order CPU, both implemented as gating of speculative loads at issue,
and measures their cost on Embench-IoT 1.0:

| ID | Mitigation | Where | Knob |
|----|-----------|-------|------|
| M0 | none (baseline) | – | `--spec-load Unsafe` |
| M1 | **Fence**: no load issues while an older conditional/indirect branch is unresolved (≈ `lfence` after every branch) | IQ issue stage | `--spec-load Fence` |
| M2 | **STT-lite**: only loads whose *address* derives from a still-speculative load are delayed (Speculative Taint Tracking, explicit channels only) | IQ issue stage + per-register taint | `--spec-load STT` |

Security counters added to `stats.txt` (`system.cpu.spectre.*`):
`specLoadsIssued`, `taintedLoadsIssued`, `squashedSpecLoads`,
`squashedTaintedLoads`, `gatedLoads`, `gatedLoadCycles`.

## Layout

```
gem5-patches/0001-spectre-mitigations.patch   all gem5 changes (one patch, src/cpu/o3 only)
configs/spectre_se.py      SE-mode system: 1 O3 core, L1I/L1D/L2, DDR4
workloads/                 Makefile + gem5 "board" for Embench-IoT 1.0
tests/spec_v1.c            Spectre-v1-*shaped* kernel for validating counters
scripts/run_sweep.py       experiment matrix, runs gem5 in parallel
scripts/parse_stats.py     data/raw/*/stats.txt -> data/results.csv
scripts/plot.py            data/results.csv -> figures/*.pdf + summary.tex
```

## 1. Apply the patch and rebuild gem5

The patch is against the `v26.0.0.0` tag. You need an **X86** build.

```bash
cd ~/gem5                          # your gem5 checkout (v26.0.0.0)
git apply --check /path/to/spectre-gem5/gem5-patches/0001-spectre-mitigations.patch
git apply        /path/to/spectre-gem5/gem5-patches/0001-spectre-mitigations.patch
scons build/X86/gem5.opt -j$(nproc)          # incremental if X86 was built
```

If the final link is killed (`ld terminated with signal 9`), it ran out of
memory; relink with
`scons build/X86/gem5.opt -j1 --linker=gold --limit-ld-memory-usage`.

To undo the patch later: `git apply -R <patch>`.

**Upgrading from the earlier version of this project** (which also had the
predictor-flush and retpoline mitigations, P1/P2): the load-gating code is
unchanged, so a gem5 built with the old patch gives identical results for
every experiment here and you do not need to rebuild. To get a clean
M-only tree anyway, revert the old patch and apply this one:
`git apply -R old.patch && git apply gem5-patches/0001-spectre-mitigations.patch`,
then rebuild. Run directories from earlier versions use other names and
config keys; delete `data/raw` before re-running the sweep.

## 2. Build the workloads

Needs `gcc` with static glibc (`libc6-dev` on Ubuntu) and `git`.

```bash
cd /path/to/spectre-gem5
make -C workloads GEM5=~/gem5          # clones Embench-IoT 1.0, builds workloads/bin/*
make -C workloads GEM5=~/gem5 check-native   # optional: host sanity check, all PASS
make -C tests     GEM5=~/gem5          # tests/spec_v1
```

`GEM5` is only used for `include/gem5/m5ops.h` and the x86 m5-op assembly;
no separate `libm5.a` build is required. `CPU_MHZ` (default 5) scales the
length of each benchmark's region of interest (about 10–20 M instructions at 5).

## 3. Smoke test (under a minute)

```bash
G=~/gem5/build/X86/gem5.opt
$G -d m5out/smoke configs/spectre_se.py --binary tests/spec_v1 --spec-load Unsafe
grep spectre m5out/smoke/stats.txt | head -6
```

Or run the validation experiment through the driver and check the invariants:

```bash
scripts/run_sweep.py --gem5 $G --exp validate
scripts/parse_stats.py
python3 - <<'EOF'
import pandas as pd
d = pd.read_csv("data/results.csv").query("bench == 'spec_v1'").set_index("spec_load")
print(d[["spec_loads_issued","tainted_loads_issued","squashed_tainted_loads","gated_loads","exit_code"]])
assert d.loc["Fence","spec_loads_issued"] == 0
assert d.loc["STT","tainted_loads_issued"] == 0
assert d.loc["Unsafe","squashed_tainted_loads"] > 0
assert (d.exit_code == 0).all()
print("validation OK")
EOF
```

Expected: Unsafe issues tainted loads transiently; Fence issues **no** load
under an unresolved branch; STT issues speculative loads but **no** tainted
ones; the program output (`sink=1772378` in `gem5.log`) is identical in all
three. Reference values from our build (default system):

| policy | cycles | specLoadsIssued | taintedLoadsIssued | squashedTaintedLoads | gatedLoads |
|---|---:|---:|---:|---:|---:|
| Unsafe | 407,946 | 147,858 | 24,189 | 6,854 | 0 |
| Fence | 605,523 | 0 | 0 | 0 | 119,756 |
| STT | 403,597 | 117,807 | 0 | 0 | 24,188 |

`spec_v1.c` is written so the leak shape actually reaches the backend in
gem5: the out-of-bounds calls are chosen at random *without* a branch (a
correlated branch would let TAGE predict the bounds check), the bound is
delayed by a chain of multiplies rather than `div` (gem5's microcoded x86
`div` squashes younger code on its micro-branch exits), and the second load
uses scaled addressing rather than `shl` (see the x86 flags note below).

## 4. Run everything

```bash
scripts/run_sweep.py --gem5 $G -j $(nproc)    # 123 distinct runs
scripts/parse_stats.py                         # -> data/results.csv
scripts/plot.py                                # -> figures/*.pdf, figures/summary.tex
```

`run_sweep.py` skips runs that already finished, so it is safe to interrupt
and re-run. Use `--exp <names>` to run a subset, `--benches` to restrict
the benchmarks, and `--dry-run` to print the gem5 command lines.

| Experiment (`--exp`) | Matrix | Figure(s) |
|---|---|---|
| `validate` | spec_v1 × {Unsafe, Fence, STT} | `fig_security.pdf` (left) |
| `mitigations` | 8 benches × {Unsafe, Fence, STT} | `fig_overhead.pdf`, `fig_attribution.pdf`, `fig_slowdown_vs_exposure.pdf`, `fig_security.pdf` (right), `summary.tex` |
| `rob` | 4 benches × ROB {32, 64, 128, 192, 256, 384} × {Unsafe, Fence, STT} | `fig_rob_sensitivity.pdf` |
| `l1d` | 4 benches × L1D {2, 4, 8, 32} KiB × {Unsafe, Fence, STT} | `fig_l1d_sensitivity.pdf` |

The sensitivity benchmarks are huffbench and sglib-combined (large Fence
cost, small STT cost), nettle-aes (STT costs as much as Fence) and
nsichneu (largest Fence cost, no STT cost). Each run takes about a minute;
the full sweep is about two CPU-hours.

The `l1d` sweep exists because Embench's data fits in a 32 KiB L1D, so at
the default size loads never miss and memory latency never affects how long
a branch takes to resolve. Shrinking the L1D makes loads, including those
feeding branch conditions, miss to the L2 (10-cycle tags and data, plus
the response), which keeps the speculation window open longer.

What each figure shows:

| Figure | Content |
|---|---|
| `fig_security.pdf` | Left: the security counters on `spec_v1` per policy (the validation); a printed "0" is a measured zero. Right: tainted loads issued PKI on Embench without mitigation, and the transient (squashed) part of them. Both policies make these 0. |
| `fig_overhead.pdf` | Slowdown of Fence and STT per benchmark, plus geomean, with values on the bars. The headline result. |
| `fig_attribution.pdf` | Why the cost differs: how many loads each policy holds back (PKI) and how long each one waits on average. |
| `fig_slowdown_vs_exposure.pdf` | Each policy's slowdown against the unmitigated count of the loads it would hold back (speculative loads for Fence, tainted loads for STT). |
| `fig_rob_sensitivity.pdf`, `fig_l1d_sensitivity.pdf` | Slowdown and mean hold time vs. ROB size / L1D capacity (log2 axis), one column per policy, one line per swept benchmark; the L1D figure adds L1D misses PKI to confirm the smaller caches really miss. Only benchmarks the experiment actually swept are drawn. |
| `summary.tex` | Unmitigated IPC and slowdown per policy (booktabs). |

Every figure is a vector PDF with embedded fonts; include with
`\includegraphics[width=\columnwidth]{figures/fig_overhead.pdf}`.
`summary.tex` needs `\usepackage{booktabs}`.

## Default system

x86 O3 at 3 GHz, 8-wide, ROB 192 (IQ = ROB/3, LQ = SQ = ROB/4, physical
registers scaled with ROB), LTAGE + 4K-entry BTB + RAS-16 + simple indirect
predictor, 32 KiB 8-way L1I/L1D, 1 MiB 16-way L2, DDR4-2400, no prefetchers.
All flags: `gem5.opt configs/spectre_se.py --help`.

## Workloads

Embench-IoT 1.0, built `-O2 -static` for x86-64 Linux, `CPU_MHZ=5`,
`WARMUP_HEAT=1` (one untimed iteration before the ROI warms caches and
predictors). Embench's `start_trigger`/`stop_trigger` are mapped to
`m5_reset_stats`/`m5_dump_stats` (`workloads/gem5_board.c`), so the first
stats dump is exactly the timed region. Embench's own self-check sets the exit
code, which is recorded per run (`exit_code` column); every run must be 0.

Chosen to span behaviour (cachegrind on the host, relative only):

| Benchmark | Why |
|---|---|
| matmult-int | regular loops, predictable branches |
| crc32 | very predictable branches; table lookups whose address depends on loaded data |
| nettle-aes | few branches; T-table load→load chains (STT-relevant) |
| huffbench | data-dependent, hard-to-predict branches |
| nsichneu | extremely branch-dense but predictable state machine |
| sglib-combined | linked lists / trees: pointer chasing under branches |
| slre | regex matcher: recursion, many calls/returns |
| wikisort | merge sort through a function-pointer comparator: many loads under branches |

## Implementation notes and approximations

**Speculation window (M1/M2).** Each cycle, before issue, the IQ finds the
oldest conditional, indirect or return branch that has not executed. A
mispredicted branch keeps the window open until the IQ has squashed its
wrong path. Direct unconditional branches are excluded: they are resolved at
decode. Loads younger than that branch are *speculative*. Held loads leave the
ready queue and are re-checked every cycle. Gating at issue blocks both the
TLB and the cache access. Stores are not gated, since gem5 stores do not
touch the cache before commit.

**Taint (M2).** At dispatch every instruction gets `taintRoot` = the youngest
load any source register derives from; a load's own result has root = its
own sequence number. A value is tainted iff its root is younger than the
oldest unresolved branch, so taint clears itself when the window moves past
the root. This is STT's "youngest root of taint", for explicit channels
only. Implicit channels (tainted branch conditions) and store-to-load
forwarding are not modeled. x86 sub-word loads that merge into their
destination also read the old destination, which makes taint slightly
conservative.

**x86 flags in gem5.** gem5's x86 micro-ops that write flags (e.g. `shl`,
`add`) merge into the previous flags value, so they *read* the condition
codes of the last flag writer, often the `cmp` feeding a branch. In stock
gem5 this already serializes some address computations behind the branch
condition, independent of any mitigation. It makes the baseline a little
less speculative than real hardware and probably understates the cost of
Fence/STT somewhat. Mention it as a threat to validity.

**Scope.** Only Spectre-v1 (bounds-check bypass) mitigations that gate
loads are modeled. Branch-target-injection (v2) defences such as predictor
flushing or retpolines are out of scope.

**Limitations.** SE mode (no OS); single core, single thread; no attacker or timing measurement (security is measured with
the leak-footprint counters); Embench working sets are small and mostly fit
in L1, so the workloads are not memory-bound.

