#!/usr/bin/env python3
"""Run the experiment matrix in parallel.

Every run is identified by its full configuration, so a configuration shared
by several experiments (e.g. the Unsafe/ROB-192 baseline) is simulated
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
# Smaller set for the microarchitecture sensitivity sweeps: the two with
# the largest Fence cost but small STT cost (huffbench, sglib-combined),
# the one where STT costs as much as Fence (nettle-aes), and the one where
# Fence costs most and STT nothing (nsichneu).
SENS_BENCHES = ["huffbench", "sglib-combined", "nettle-aes", "nsichneu"]

BASE = dict(spec_load="Unsafe", rob=192, l1d=32)

POLICIES = ["Unsafe", "Fence", "STT"]      # M0 baseline, M1, M2
ROB_SIZES = [32, 64, 128, 192, 256, 384]
# L1D capacity in KiB. Embench data fits in 32 KiB (no misses); shrinking
# the L1D makes loads, including those feeding branch conditions, miss to
# the L2, which lengthens branch resolution and so the speculation window.
L1D_SIZES = [2, 4, 8, 32]


def cfg(**kw):
    c = dict(BASE)
    c.update(kw)
    return c


def experiments(benches, sens):
    exps = {}
    exps["validate"] = [cfg(bench="spec_v1", spec_load=s) for s in POLICIES]
    exps["mitigations"] = [cfg(bench=b, spec_load=s) for b, s in
                           itertools.product(benches, POLICIES)]
    exps["rob"] = [cfg(bench=b, rob=r, spec_load=s) for b, r, s in
                   itertools.product(sens, ROB_SIZES, POLICIES)]
    exps["l1d"] = [cfg(bench=b, l1d=k, spec_load=s) for b, k, s in
                   itertools.product(sens, L1D_SIZES, POLICIES)]
    return exps


def run_name(c):
    return (f"{c['bench']}__sl-{c['spec_load']}__rob-{c['rob']}"
            f"__l1d-{c['l1d']}k")


def binary(bench):
    if bench == "spec_v1":
        return os.path.join(ROOT, "tests", "spec_v1")
    return os.path.join(ROOT, "workloads", "bin", bench)


def command(gem5, c, outdir):
    return [gem5, "-d", outdir, CONFIG, "--binary", binary(c["bench"]),
            "--spec-load", c["spec_load"], "--rob", str(c["rob"]),
            "--l1d-size", f"{c['l1d']}KiB"]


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
