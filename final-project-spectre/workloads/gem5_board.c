/* Embench "board support" for gem5 SE mode.
 *
 * start_trigger()/stop_trigger() bracket the timed region of every Embench
 * benchmark, so we map them to gem5's m5 ops: statistics are reset at the
 * start of the region of interest (ROI) and dumped at its end. Built with
 * -DNATIVE the triggers are no-ops, so the same binary logic can be run on
 * the host to check that the benchmarks verify correctly. */

#include <support.h>

#ifndef NATIVE
#include <gem5/m5ops.h>
#endif

void
initialise_board (void)
{
}

void __attribute__ ((noinline)) __attribute__ ((externally_visible))
start_trigger (void)
{
#ifndef NATIVE
  m5_reset_stats (0, 0);
#endif
}

void __attribute__ ((noinline)) __attribute__ ((externally_visible))
stop_trigger (void)
{
#ifndef NATIVE
  m5_dump_stats (0, 0);
#endif
}
