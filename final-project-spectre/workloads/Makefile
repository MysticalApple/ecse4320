# Builds Embench-IoT 1.0 benchmarks as static x86-64 Linux binaries for
# gem5 SE mode, with the timed region bracketed by m5 ops (gem5_board.c).
#
#   make                 # gem5 binaries   -> bin/<bench>
#   make native          # host binaries   -> bin-native/<bench> (no m5 ops)
#   make check-native    # run host binaries, all must exit 0
#
# Variables: GEM5 (gem5 source tree), EMBENCH (Embench checkout).

GEM5    ?= $(HOME)/gem5
EMBENCH ?= $(CURDIR)/embench-iot
EMBENCH_TAG := embench-1.0

# Default set (see README): spans branch predictability, indirect calls,
# recursion and load->load chains. Any Embench benchmark name works, e.g.
# `make BENCHES="ud statemate"`.
BENCHES ?= matmult-int crc32 huffbench nettle-aes nsichneu sglib-combined \
           slre wikisort

CC      ?= gcc
CFLAGS  ?= -O2 -std=c17
# CPU_MHZ scales the ROI length (1 = Embench reference, ~2-4M insts;
# 5 = ~10-20M insts). WARMUP_HEAT=1 runs the kernel once before the ROI to
# warm caches and predictors.
CPU_MHZ ?= 5
DEFS    := -DCPU_MHZ=$(CPU_MHZ) -DWARMUP_HEAT=1
INC     := -I$(EMBENCH)/support -I$(GEM5)/include
LDLIBS  := -lm

src = $(wildcard $(EMBENCH)/src/$(1)/*.c)
SUPPORT = $(EMBENCH)/support/main.c $(EMBENCH)/support/beebsc.c gem5_board.c
M5OP    = $(GEM5)/util/m5/src/abi/x86/m5op.S

all: $(addprefix bin/,$(BENCHES))
native: $(addprefix bin-native/,$(BENCHES))

$(EMBENCH)/support/main.c:
	git clone https://github.com/embench/embench-iot $(EMBENCH)
	cd $(EMBENCH) && git checkout -q $(EMBENCH_TAG)

bin/%: $(EMBENCH)/support/main.c gem5_board.c
	@mkdir -p bin
	$(CC) $(CFLAGS) $(DEFS) $(INC) -static -o $@ \
	    $(call src,$*) $(SUPPORT) $(M5OP) $(LDLIBS)

bin-native/%: $(EMBENCH)/support/main.c gem5_board.c
	@mkdir -p bin-native
	$(CC) $(CFLAGS) $(DEFS) -DNATIVE $(INC) -static -o $@ \
	    $(call src,$*) $(SUPPORT) $(LDLIBS)

check-native: native
	@for b in $(BENCHES); do \
	    if ./bin-native/$$b; then echo "PASS $$b"; else echo "FAIL $$b"; fi; \
	done

clean:
	rm -rf bin bin-native

.PHONY: all native check-native clean
