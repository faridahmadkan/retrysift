# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Small labeled holdout for one imaginary tool/server. No threshold fitting."""

import argparse
from itertools import combinations
from pathlib import Path

from retrysift.privacy import safe_sentence
from retrysift.semantic import THRESHOLD, clusters, load

# Positive sets include exact duplicates. Every cross-label pair is a negative.
CASES = {
    "capacity": ["disk is full", "no space on disk", "disk is full"],
    "access": ["permission denied", "access denied", "permission denied"],
    "timeout": ["request timed out", "the request timed out", "request timeout"],
    "refused": ["connection refused", "the connection was refused"],
    "reset": ["connection reset", "the connection was reset"],
    "missing": ["file not found", "the file is missing"],
    "exists": ["file already exists", "the file already exists"],
    "busy": ["server busy", "the server is busy"],
    "rate": ["rate limit exceeded", "too many requests"],
}


def evaluate(path: Path) -> None:
    cases = [(label, t) for label, items in CASES.items() for t in items]
    assert all(safe_sentence(t) == t for _, t in cases)
    grouped = clusters([t for _, t in cases], load(path))
    group_of = {t: k for k, (members, _) in enumerate(grouped) for t in members}
    print(f"{len(cases)} examples · cosine threshold {THRESHOLD}")
    for mode in ("exact", "semantic"):
        tp = fp = fn = 0
        spurious = set()
        missed = set()
        for (a, x), (b, y) in combinations(cases, 2):
            same = x == y if mode == "exact" else group_of[x] == group_of[y]
            if same and a == b:
                tp += 1
            elif same:
                fp += 1
                spurious.add((x, y))
            elif a == b:
                fn += 1
                missed.add((x, y))
        print(
            f"{mode} TP={tp} FP={fp} FN={fn} precision={tp / (tp + fp):.3f} recall={tp / (tp + fn):.3f}"
        )
        if mode == "semantic":
            print("False merges", sorted(spurious))
            print("Missed pairs", sorted(missed))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("model_dir", type=Path)
    evaluate(p.parse_args().model_dir)
