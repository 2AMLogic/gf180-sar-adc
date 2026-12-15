"""Replay one of DR-0054's four select-sum failures and inspect the accepted samples."""

import argparse
import sys
from bisect import bisect_left
from pathlib import Path

FLOW = Path(__file__).resolve().parents[3] / "design/sar-logic/flow"
sys.path.insert(0, str(FLOW))
import probe_code_readout
from probe_common import parse_section_tables

# These shortened transients include the maximum reported by each fleet job.
POINTS = {
    "ss_-40c_2.97v": ("ss", -40, 2.97, "2.6u"),
    "ss_-40c_3.30v": ("ss", -40, 3.30, "2.6u"),
    "ss_27c_3.63v": ("ss", 27, 3.63, "33.5u"),
    "sf_125c_2.97v": ("sf", 125, 2.97, "2.6u"),
}
WEIGHTS = (256, 128, 64, 32, 16, 8, 4, 2, 1)
LEGS = [f"df_sel_{side}_n_{w}n" for w in WEIGHTS for side in ("hi", "lo")]
NODES = ["df_nside", *LEGS, "df_err", "se_err"]


def report(log: Path, vdd: float) -> None:
    tables = parse_section_tables(log.read_text(), "---READOUT")
    samples = {node: tables[f"extra{k}"] for k, node in enumerate(NODES)}
    raw = samples["df_nside"]
    times = [t for t, _ in raw]
    for node, values in samples.items():
        if [t for t, _ in values] != times:
            raise ValueError(f"misaligned timepoints for {node} in {log}")

    # The manifest scores nside_df from 1.5 us. Keep the peak's row index
    # throughout, including for the individual legs on either side of it.
    peak = max((i for i, t in enumerate(times) if t >= 1.5e-6), key=lambda i: raw[i][1])
    window = [i for i, t in enumerate(times) if abs(t - times[peak]) <= 0.4e-9]
    print(f"peak {raw[peak][1]:.8f} at {times[peak] * 1e6:.10f} us")
    clipped = sum(min(samples[leg][peak][1], vdd) for leg in LEGS) / vdd
    print(f"sum with each leg capped at VDD on the peak sample: {clipped:.8f}")
    # ngspice's old MAX report printed six significant digits for at=.
    # FIND at that printed time interpolates between adjacent accepted rows.
    rounded = float(f"{times[peak]:.5e}")
    right = bisect_left(times, rounded)
    if rounded < times[0] or right == len(times):
        raise ValueError("rounded peak time outside the recorded transient")

    def at_rounded(node: str) -> float:
        values = samples[node]
        if rounded == times[right]:
            return values[right][1]
        left = right - 1
        fraction = (rounded - times[left]) / (times[right] - times[left])
        return values[left][1] + fraction * (values[right][1] - values[left][1])

    print(f"rounded {rounded * 1e6:g} us, interpolated raw sum {at_rounded('df_nside'):.5f}")
    print("weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)")
    for w in WEIGHTS:
        hi_node = f"df_sel_hi_n_{w}n"
        lo_node = f"df_sel_lo_n_{w}n"
        hi = samples[hi_node]
        lo = samples[lo_node]
        print(f"{w:6d} {hi[peak][1]:12.7f} {lo[peak][1]:12.7f}"
              f" {max(hi[i][1] for i in window):11.7f} {max(lo[i][1] for i in window):11.7f}"
              f" {at_rounded(hi_node):15.7f} {at_rounded(lo_node):15.7f}")

    print("time(us)       raw sum      asserted legs   weights with both above VDD/2")
    for i in window:
        count = 0
        overlaps = []
        for w in WEIGHTS:
            hi = samples[f"df_sel_hi_n_{w}n"][i][1] > vdd / 2
            lo = samples[f"df_sel_lo_n_{w}n"][i][1] > vdd / 2
            count += int(hi) + int(lo)
            if hi and lo:
                overlaps.append(str(w))
        print(f"{times[i] * 1e6:.10f} {raw[i][1]:12.8f} {count:12d}   {','.join(overlaps) or 'none'}")
    for node in ("df_err", "se_err"):
        errors = [value for t, value in samples[node] if t >= 1.5e-6]
        print(f"{node} over the scored portion: {min(errors):g} to {max(errors):g}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("point", choices=POINTS)
    parser.add_argument("directory", type=Path, help="scratch directory for the deck and ngspice log")
    args = parser.parse_args()
    corner, temp, vdd, stop = POINTS[args.point]
    result = probe_code_readout.main([
        "sar-logic-functional-gates", "--tag", "df", "--corner", corner, "--temp", str(temp),
        "--vdd", str(vdd), "--until", stop, "--timeout", "1200", "--nodes", ",".join(NODES),
        "--keep", str(args.directory),
    ])
    if result == 0:
        report(args.directory / f"readout_{args.point}.log", vdd)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
