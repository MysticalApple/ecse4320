/* Validation kernel for the speculative-load counters.
 *
 * It reproduces only the *code shape* of a Spectre-v1 bounds-check bypass:
 *     if (x < bound) y = table2[table1[x]];
 * The bound check is mostly in bounds and, at pseudo-random points the
 * predictor cannot learn, given an out-of-bounds index, so the core mispredicts and transiently executes the
 * dependent load chain. There is no secret and no timing measurement; the
 * program just lets us check, inside gem5, that
 *   - Unsafe: the dependent (tainted) load issues transiently,
 *   - Fence:  no load issues under an unresolved branch,
 *   - STT:    the first load may issue, the dependent one never does,
 * and that the program's result is identical under every policy.
 */
#include <stdint.h>
#include <stdio.h>

#ifndef NATIVE
#include <gem5/m5ops.h>
#else
#define m5_reset_stats(a, b)
#define m5_dump_stats(a, b)
#endif

#define N 16
#define ITERS 20000

uint8_t table1[N + 256];
/* uint64_t elements so the index is scaled by the addressing mode. An
 * explicit `* 64` compiles to `shl`, and gem5's x86 `shl` merges the old
 * flags, so it would wait for the bounds-check `cmp` and serialize the
 * dependent load behind the branch condition. */
uint64_t table2[256];
volatile uint64_t bound = N;
volatile uint64_t one = 1;
uint64_t sink;

static void __attribute__((noinline))
victim(uint64_t x)
{
    /* A chain of dependent multiplies by 1 makes the bound check resolve
     * late, widening the speculation window in which the body runs ahead
     * of the check. (x86 `div` is microcoded in gem5 and its internal
     * micro-branches squash the younger code, so it would not work.) */
    uint64_t b = bound, m = one;
    b *= m; b *= m; b *= m; b *= m; b *= m; b *= m; b *= m; b *= m;
    if (x < b)
        sink += table2[table1[x]];
}

int
main(void)
{
    for (int i = 0; i < N + 256; i++)
        table1[i] = (uint8_t)(i * 37);
    for (int i = 0; i < 256; i++)
        table2[i] = i;

    uint32_t rng = 12345;
    m5_reset_stats(0, 0);
    for (int i = 0; i < ITERS; i++) {
        /* xorshift: about 1 in 8 calls is out of bounds, at random.
         * Computed without a branch: a branch on the same condition
         * here would let the predictor's global history foresee the
         * bounds check. */
        rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5;
        uint64_t x = (uint64_t)(i % N) + 256 * (uint64_t)((rng & 7) == 0);
        victim(x);
    }
    m5_dump_stats(0, 0);

    printf("sink=%llu\n", (unsigned long long)sink);
    return 0;
}
