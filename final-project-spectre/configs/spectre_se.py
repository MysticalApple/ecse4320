# gem5 SE-mode configuration for the Spectre-mitigation study.
#
# One out-of-order x86 core with a private L1I/L1D, an L2, and DDR4. All
# mitigation knobs added by gem5-patches/ are exposed as flags:
#
#   --spec-load {Unsafe,Fence,STT}    load gating in the IQ        (M0/M1/M2)
#   --bp-flush-period 10us            IBPB-like predictor flush    (P1)
#   --restrict-indirect / --restrict-returns  retpoline-like       (P2)
#
# Example:
#   build/X86/gem5.opt -d m5out/test configs/spectre_se.py \
#       --binary workloads/bin/crc32 --spec-load STT --bp ltage
#
# The workload brackets its region of interest with m5_reset_stats /
# m5_dump_stats, so the FIRST stats dump in stats.txt is the ROI.

import argparse
import json
import os

import m5
from m5.objects import *

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--binary", required=True)
parser.add_argument("--args", default="", help="workload arguments")

# Mitigations
parser.add_argument(
    "--spec-load", default="Unsafe", choices=["Unsafe", "Fence", "STT"]
)
parser.add_argument(
    "--bp-flush-period",
    default="0ns",
    help="predictor flush period, e.g. 10us (0ns disables)",
)
parser.add_argument("--restrict-indirect", action="store_true")
parser.add_argument("--restrict-returns", action="store_true")

# Microarchitecture
parser.add_argument(
    "--bp", default="ltage", choices=["local", "tournament", "ltage"]
)
parser.add_argument("--rob", type=int, default=192, help="ROB entries")
parser.add_argument("--width", type=int, default=8, help="pipeline width")
parser.add_argument(
    "--frontend-depth",
    type=int,
    default=1,
    help="fetch->decode and decode->rename delay in cycles "
    "(raises the branch misprediction penalty)",
)
parser.add_argument("--clock", default="3GHz")
parser.add_argument("--l1d-size", default="32KiB")
parser.add_argument("--l1i-size", default="32KiB")
parser.add_argument("--l2-size", default="1MiB")
parser.add_argument(
    "--max-insts", type=int, default=0, help="stop after N insts (0 = off)"
)
args = parser.parse_args()


# ---------------------------------------------------------------- caches
class L1I(Cache):
    assoc = 8
    tag_latency = 1
    data_latency = 1
    response_latency = 1
    mshrs = 8
    tgts_per_mshr = 16


class L1D(Cache):
    assoc = 8
    tag_latency = 2
    data_latency = 2
    response_latency = 2
    mshrs = 16
    tgts_per_mshr = 16
    write_buffers = 16


class L2(Cache):
    assoc = 16
    tag_latency = 10
    data_latency = 10
    response_latency = 4
    mshrs = 32
    tgts_per_mshr = 16
    write_buffers = 16


# ------------------------------------------------------- branch predictor
def make_bp():
    cond = {
        "local": lambda: LocalBP(),
        "tournament": lambda: TournamentBP(),
        "ltage": lambda: LTAGE(),
    }[args.bp]()
    return BranchPredictor(
        conditionalBranchPred=cond,
        flushPeriod=args.bp_flush_period,
        restrictIndirect=args.restrict_indirect,
        restrictReturns=args.restrict_returns,
    )


# --------------------------------------------------------------- the core
def make_cpu():
    cpu = X86O3CPU()
    w = args.width
    cpu.fetchWidth = cpu.decodeWidth = cpu.renameWidth = w
    cpu.dispatchWidth = cpu.issueWidth = cpu.wbWidth = cpu.commitWidth = w
    cpu.squashWidth = w
    cpu.fetchToDecodeDelay = args.frontend_depth
    cpu.decodeToRenameDelay = args.frontend_depth

    # Scale the rest of the instruction window with the ROB so that the
    # ROB-size sweep is not bottlenecked by another structure.
    rob = args.rob
    cpu.numROBEntries = rob
    cpu.instQueues = [IQUnit(numEntries=max(32, rob // 3))]
    cpu.LQEntries = max(16, rob // 4)
    cpu.SQEntries = max(16, rob // 4)
    cpu.numPhysIntRegs = rob + 64
    cpu.numPhysFloatRegs = rob + 64
    cpu.numPhysVecRegs = max(256, rob + 64)
    # x86 needs several CC registers per in-flight instruction
    cpu.numPhysCCRegs = 5 * (rob + 64)

    cpu.specLoadPolicy = args.spec_load
    cpu.branchPred = make_bp()
    if args.max_insts:
        cpu.max_insts_any_thread = args.max_insts
    return cpu


# ------------------------------------------------------------- the system
system = System()
system.clk_domain = SrcClockDomain(
    clock=args.clock, voltage_domain=VoltageDomain()
)
system.mem_mode = "timing"
system.mem_ranges = [AddrRange("2GiB")]

system.cpu = make_cpu()
system.cpu.icache = L1I(size=args.l1i_size)
system.cpu.dcache = L1D(size=args.l1d_size)
system.cpu.icache_port = system.cpu.icache.cpu_side
system.cpu.dcache_port = system.cpu.dcache.cpu_side

system.l2bus = L2XBar()
system.cpu.icache.mem_side = system.l2bus.cpu_side_ports
system.cpu.dcache.mem_side = system.l2bus.cpu_side_ports
system.l2cache = L2(size=args.l2_size)
system.l2cache.cpu_side = system.l2bus.mem_side_ports

system.membus = SystemXBar()
system.l2cache.mem_side = system.membus.cpu_side_ports

system.cpu.createInterruptController()
system.cpu.interrupts[0].pio = system.membus.mem_side_ports
system.cpu.interrupts[0].int_requestor = system.membus.cpu_side_ports
system.cpu.interrupts[0].int_responder = system.membus.mem_side_ports
system.system_port = system.membus.cpu_side_ports

system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR4_2400_8x8(range=system.mem_ranges[0])
system.mem_ctrl.port = system.membus.mem_side_ports

system.workload = SEWorkload.init_compatible(args.binary)
process = Process(cmd=[args.binary] + args.args.split())
system.cpu.workload = process
system.cpu.createThreads()

root = Root(full_system=False, system=system)
m5.instantiate()
exit_event = m5.simulate()

# Record how the run ended: the workload's exit code is Embench's
# self-verification result (0 = output correct).
result = {
    "cause": exit_event.getCause(),
    "exit_code": exit_event.getCode(),
    "ticks": m5.curTick(),
    "config": vars(args),
}
with open(os.path.join(m5.options.outdir, "result.json"), "w") as f:
    json.dump(result, f, indent=2)
print(f"Exiting @ tick {m5.curTick()} because {exit_event.getCause()}")
