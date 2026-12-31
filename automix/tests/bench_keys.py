"""Key detection benchmark on synthetic tracks (not a test; about a minute on 4 cores):

    python tests/bench_keys.py [seed ...]

Every style in all 12 keys, three minor for every major. The weights in keys.py were tuned on other
tracks (seed 1 of an earlier version of this generator), so any seed here is unseen data. Synthetic
tracks only compare methods with each other; they do not predict the hit rate on real music.
"""
from __future__ import annotations

import collections
import multiprocessing as mp
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

from keygen import SR, STYLES, key_track  # noqa: E402

from automix.keys import UNSURE_BELOW, _key_name, compatibility, detect_key  # noqa: E402


def _one(job):
    style, pc, minor, seed = job
    want, est = _key_name(minor, pc)[1], detect_key(key_track(style, pc, bool(minor), seed), SR)
    return style, "right" if est.camelot == want else compatibility(want, est.camelot), est.alternative == want, est.confidence


def main() -> None:
    seeds = [int(s) for s in sys.argv[1:]] or [2]
    jobs = [(s, pc, int((pc + i + seed) % 4 != 0), seed) for seed in seeds for i, s in enumerate(STYLES) for pc in range(12)]
    with mp.get_context("spawn").Pool() as pool:
        rows = pool.map(_one, jobs, chunksize=2)
    for style in STYLES:
        print(f"{style:8}", dict(collections.Counter(r[1] for r in rows if r[0] == style)))
    right = sum(r[1] == "right" for r in rows)
    sure = [r for r in rows if r[3] >= UNSURE_BELOW]
    print(f"right: {right} of {len(rows)}; right or runner-up: {right + sum(r[2] for r in rows)}")
    print(f"confidence {UNSURE_BELOW:g} or more: {sum(r[1] == 'right' for r in sure)} of {len(sure)} right")


if __name__ == "__main__":
    main()
