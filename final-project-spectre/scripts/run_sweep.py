#!/usr/bin/env python3
"""Run the experiment matrix in parallel.

Every run is identified by its full configuration, so a configuration shared
by several experiments (e.g. the LTAGE/Unsafe/ROB-192 baseline) is simulated
once. Finished runs (result.json present) are skipped, so the script can be
re-run after an interruption.

    scripts/run_sweep.py --gem5 ~/gem5/build/X86/gem5.opt -j 8
    scripts/run_sweep.py --exp validate mitigations --dry-run
"""

import argparse
import itertools
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "configs", "spectre_se.py")
RAW = os.path.join(ROOT, "data", "raw")

BENCHES = ["matmult-int", "crc32", "huffbench", "nettle-aes", "nsichneu",
           "sglib-combined", "slre", "wikisort"]
# Smaller set for the microarchitecture sensitivity sweeps.
SENS_BENCHES = ["crc32", "huffbench", "sglib-combined"]

BASE = dict(bp="ltage", spec_load="Unsafe", flush="0ns", ri=0, rr=0,
            rob=192, fd=1)

# Mitigation configurations (label -> overrides of BASE).
MITIGATIONS = {
    "base":          {},
    "fence":         {"spec_load": "Fence"},
    "stt":           {"spec_load": "STT"},
    "retpoline":     {"ri": 1},
    "retpoline+rsb": {"ri": 1, "rr": 1},
}
FLUSH_PERIODS = ["0ns", "1us", "10us", "100us", "1000us"]
ROB_SIZES = [64, 128, 192, 320]
FRONTEND_DEPTHS = [1, 3, 5]


def cfg(**kw):
    c = dict(BASE)
    c.update(kw)
    return c


def experiments(benches, sens):
    exps = {}
    exps["validate"] = [cfg(bench="spec_v1", spec_load=s)
                        for s in ("Unsafe", "Fence", "STT")]
    exps["predictors"] = [cfg(bench=b, bp=p) for b, p in
                          itertools.product(benches,
                                            ["local", "tournament", "ltage"])]
    exps["mitigations"] = [cfg(bench=b, **m) for b, m in
                           itertools.product(benches, MITIGATIONS.values())]
    exps["flush"] = [cfg(bench=b, bp=p, flush=f) for b, p, f in
                     itertools.product(benches, ["tournament", "ltage"],
                                       FLUSH_PERIODS)]
    exps["rob"] = [cfg(bench=b, rob=r, spec_load=s) for b, r, s in
                   itertools.product(sens, ROB_SIZES,
                                     ["Unsafe", "Fence", "STT"])]
    exps["depth"] = [cfg(bench=b, fd=d, spec_load=s) for b, d, s in
                     itertools.product(sens, FRONTEND_DEPTHS,
                                       ["Unsafe", "Fence", "STT"])]
    return exps


def run_name(c):
    return (f"{c['bench']}__bp-{c['bp']}__sl-{c['spec_load']}"
            f"__fl-{c['flush']}__ri-{c['ri']}__rr-{c['rr']}"
            f"__rob-{c['rob']}__fd-{c['fd']}")


def binary(bench):
    if bench == "spec_v1":
        return os.path.join(ROOT, "tests", "spec_v1")
    return os.path.join(ROOT, "workloads", "bin", bench)


def command(gem5, c, outdir):
    cmd = [gem5, "-d", outdir, CONFIG, "--binary", binary(c["bench"]),
           "--bp", c["bp"], "--spec-load", c["spec_load"],
           "--bp-flush-period", c["flush"], "--rob", str(c["rob"]),
           "--frontend-depth", str(c["fd"])]
    if c["ri"]:
        cmd.append("--restrict-indirect")
    if c["rr"]:
        cmd.append("--restrict-returns")
    return cmd


def run_one(gem5, c):
    outdir = os.path.join(RAW, run_name(c))
    if os.path.exists(os.path.join(outdir, "result.json")):
        return run_name(c), "cached"
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "gem5.log"), "w") as log:
        rc = subprocess.call(command(gem5, c, outdir), stdout=log,
                             stderr=subprocess.STDOUT)
    return run_name(c), "ok" if rc == 0 else f"FAILED (rc={rc})"


def main():
    exps = experiments(BENCHES, SENS_BENCHES)
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--gem5", default=os.path.expanduser(
        "~/gem5/build/X86/gem5.opt"))
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--exp", nargs="+", default=list(exps),
                    choices=list(exps))
    ap.add_argument("--benches", nargs="+",
                    help="restrict to these benchmarks")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    if a.benches:
        exps = experiments(a.benches,
                           [b for b in SENS_BENCHES if b in a.benches]
                           or a.benches[:1])

    # De-duplicate configurations shared between experiments.
    jobs = {}
    for e in a.exp:
        for c in exps[e]:
            jobs[run_name(c)] = c
    for c in jobs.values():
        if not os.path.exists(binary(c["bench"])):
            sys.exit(f"missing binary {binary(c['bench'])}; build it first")

    print(f"{len(jobs)} distinct runs, {a.jobs} in parallel")
    if a.dry_run:
        for c in jobs.values():
            print(" ".join(command(a.gem5, c, os.path.join(RAW, run_name(c)))))
        return

    failed = 0
    with ThreadPoolExecutor(a.jobs) as pool:
        futs = [pool.submit(run_one, a.gem5, c) for c in jobs.values()]
        for i, f in enumerate(as_completed(futs), 1):
            name, status = f.result()
            failed += status.startswith("FAILED")
            print(f"[{i}/{len(jobs)}] {status:8s} {name}", flush=True)
    if failed:
        sys.exit(f"{failed} runs failed; see data/raw/*/gem5.log")


if __name__ == "__main__":
    main()
