"""UniGen samples of a DIMACS CNF, run inside WSL: python unigen_sample.py in.cnf out.json NUM SEED

Uses only pyunigen, which has no Windows build. The sampling set is read from "c ind" lines.
"""

import json
import sys
import time

from pyunigen import Sampler


def main() -> None:
    cnf_path, out_path, num, seed = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    sampler = Sampler(seed=seed)
    sampling_set: list[int] = []
    with open(cnf_path, encoding="utf-8") as f:
        for line in f:
            parts = line.split()
            if not parts or parts[0] == "p":
                continue
            if parts[:2] == ["c", "ind"]:
                sampling_set.extend(int(x) for x in parts[2:] if x != "0")
            elif parts[0] != "c":
                sampler.add_clause([int(x) for x in parts[:-1]])
    t0 = time.perf_counter()
    cells, hashes, samples = sampler.sample(num=num, sampling_set=sampling_set)
    elapsed = time.perf_counter() - t0
    # true literals only, the false ones make the file about 30x larger
    samples = [[lit for lit in s if lit > 0] for s in samples]
    out = {"cells": cells, "hashes": hashes, "time_s": elapsed, "samples": samples}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f)


if __name__ == "__main__":
    main()
