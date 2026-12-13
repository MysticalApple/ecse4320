#!/usr/bin/env python3
"""Collect every run in data/raw/ into data/results.csv.

Only the FIRST stats dump of each stats.txt is used: it covers the workload's
region of interest (m5_reset_stats ... m5_dump_stats). Raw counters are
normalised per kilo-instruction (PKI) where that makes sense.

    scripts/parse_stats.py            # -> data/results.csv
"""

import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
OUT = os.path.join(ROOT, "data", "results.csv")

# metric -> candidate stat names (first one present wins). Names are those
# of gem5 v26.0; a stat that is absent (gem5 omits some zero-valued ones)
# is recorded as 0.
STATS = {
    "cycles": ["system.cpu.numCycles"],
    "insts": ["system.cpu.commitStats0.numInsts",
              "system.cpu.thread_0.numInsts", "system.cpu.committedInsts"],
    "loads": ["system.cpu.commitStats0.numLoadInsts",
              "system.cpu.commit.loads"],
    "branches": ["system.cpu.branchPred.committed_0::total"],
    "mispredicts": ["system.cpu.branchPred.mispredicted_0::total"],
    "cond_mispredicts": ["system.cpu.branchPred.mispredicted_0::DirectCond"],
    # indirect = IndirectUncond (jmp *r) + CallIndirect (call *r), summed below
    "indirect_branches": ["system.cpu.branchPred.committed_0::IndirectUncond"],
    "indirect_call_branches": [
        "system.cpu.branchPred.committed_0::CallIndirect"],
    "return_branches": ["system.cpu.branchPred.committed_0::Return"],
    "indirect_mispredicts": [
        "system.cpu.branchPred.mispredicted_0::IndirectUncond"],
    "indirect_call_mispredicts": [
        "system.cpu.branchPred.mispredicted_0::CallIndirect"],
    "return_mispredicts": ["system.cpu.branchPred.mispredicted_0::Return"],
    "squashed_insts": ["system.cpu.commit.commitSquashedInsts"],
    "l1d_misses": ["system.cpu.dcache.overallMisses::total",
                   "system.cpu.dcache.demandMisses::total"],
    "l1d_accesses": ["system.cpu.dcache.overallAccesses::total"],
    "l2_misses": ["system.l2cache.overallMisses::total"],
    "rob_full": ["system.cpu.rename.ROBFullEvents"],
    "iq_full": ["system.cpu.rename.IQFullEvents"],
    "lq_full": ["system.cpu.rename.LQFullEvents"],
    # added by the patch
    "spec_loads_issued": ["system.cpu.spectre.specLoadsIssued"],
    "tainted_loads_issued": ["system.cpu.spectre.taintedLoadsIssued"],
    "squashed_spec_loads": ["system.cpu.spectre.squashedSpecLoads"],
    "squashed_tainted_loads": ["system.cpu.spectre.squashedTaintedLoads"],
    "gated_loads": ["system.cpu.spectre.gatedLoads"],
    "gated_load_cycles": ["system.cpu.spectre.gatedLoadCycles"],
    "bp_flushes": ["system.cpu.branchPred.flushes"],
    "restricted_targets": ["system.cpu.branchPred.restrictedTargets"],
}

PKI = ["mispredicts", "cond_mispredicts", "indirect_mispredicts",
       "return_mispredicts", "squashed_insts",
       "l1d_misses", "l2_misses", "spec_loads_issued", "tainted_loads_issued",
       "squashed_spec_loads", "squashed_tainted_loads", "gated_loads",
       "branches"]


def first_dump(path):
    """Return {stat: value} for the first stats dump in stats.txt."""
    stats, started = {}, False
    with open(path) as f:
        for line in f:
            if line.startswith("---------- Begin"):
                started = True
                continue
            if line.startswith("---------- End"):
                break
            if not started or not line.strip():
                continue
            parts = line.split()
            try:
                stats[parts[0]] = float(parts[1])
            except (IndexError, ValueError):
                pass
    return stats


def parse_run(d):
    with open(os.path.join(d, "result.json")) as f:
        res = json.load(f)
    st = first_dump(os.path.join(d, "stats.txt"))
    conf = res["config"]
    row = {
        "run": os.path.basename(d),
        "bench": os.path.basename(conf["binary"]),
        "bp": conf["bp"],
        "spec_load": conf["spec_load"],
        "flush": conf["bp_flush_period"],
        "restrict_indirect": int(conf["restrict_indirect"]),
        "restrict_returns": int(conf["restrict_returns"]),
        "rob": conf["rob"],
        "frontend_depth": conf["frontend_depth"],
        "exit_code": res["exit_code"],
    }
    missing = []
    for m, names in STATS.items():
        v = next((st[n] for n in names if n in st), None)
        if v is None:
            missing.append(m)
            v = 0.0
        row[m] = v
    row["indirect_branches"] += row.pop("indirect_call_branches")
    row["indirect_mispredicts"] += row.pop("indirect_call_mispredicts")
    ki = row["insts"] / 1000.0
    row["ipc"] = row["insts"] / row["cycles"] if row["cycles"] else 0.0
    for m in PKI:
        row[m + "_pki"] = row[m] / ki if ki else 0.0
    row["avg_gate_cycles"] = (row["gated_load_cycles"] / row["gated_loads"]
                              if row["gated_loads"] else 0.0)
    return row, missing


def main():
    rows, warned = [], set()
    for name in sorted(os.listdir(RAW)) if os.path.isdir(RAW) else []:
        d = os.path.join(RAW, name)
        if not os.path.exists(os.path.join(d, "result.json")):
            continue
        row, missing = parse_run(d)
        rows.append(row)
        if row["exit_code"] != 0:
            print(f"WARNING: {name}: workload failed verification "
                  f"(exit {row['exit_code']})", file=sys.stderr)
        for m in set(missing) - warned:
            print(f"note: stat for '{m}' not found (e.g. in {name})",
                  file=sys.stderr)
        warned |= set(missing)
    if not rows:
        sys.exit("no finished runs in data/raw/")
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} runs to {os.path.relpath(OUT, ROOT)}")


if __name__ == "__main__":
    main()
