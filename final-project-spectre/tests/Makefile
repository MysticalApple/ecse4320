# Validation kernel (see spec_v1.c).  `make` -> spec_v1 for gem5,
# `make native` -> spec_v1.native for the host.
GEM5 ?= $(HOME)/gem5
CFLAGS ?= -O2

spec_v1: spec_v1.c
	$(CC) $(CFLAGS) -static -I$(GEM5)/include -o $@ $< \
	    $(GEM5)/util/m5/src/abi/x86/m5op.S

native: spec_v1.c
	$(CC) $(CFLAGS) -DNATIVE -static -o spec_v1.native $<

clean:
	rm -f spec_v1 spec_v1.native
.PHONY: native clean
