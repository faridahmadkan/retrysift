# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Offline complete-link grouping of already sanitized, unclassified failures."""

from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from .mining import PatternKey, identity
from .privacy import safe_sentence
from .store import UsageError

THRESHOLD = 0.86
MAX_SENTENCES = 256
Encoder = Callable[[list[str]], Iterable[Sequence[float]]]
_HINT = "Provide local BGE safetensors and install retrysift[semantic], or use retrysift mine."


def load(path: Path) -> Encoder:
    os.environ.update(
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_PROGRESS_BARS="1",
        TOKENIZERS_PARALLELISM="false",
    )
    try:
        root = path.expanduser().resolve(strict=True)
        expected = [("", "Transformer"), ("1_Pooling", "Pooling"), ("2_Normalize", "Normalize")]
        modules = json.loads((root / "modules.json").read_bytes())
        if [(m["path"], m["type"]) for m in modules] != [
            (p, "sentence_transformers.models." + kind) for p, kind in expected
        ] or not (root / "model.safetensors").is_file():
            raise ValueError
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(
            str(root),
            device="cpu",
            local_files_only=True,
            trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
        )
    except Exception:
        raise UsageError(_HINT) from None

    def encode(texts: list[str]) -> Iterable[Sequence[float]]:
        if any(safe_sentence(t) != t for t in texts):
            raise UsageError("Only validated redacted summaries can be embedded.")
        try:
            return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        except Exception:
            raise UsageError(_HINT) from None

    return encode


def _normalized(row: Sequence[float]) -> list[float]:
    norm = math.hypot(*row)
    if not norm or not math.isfinite(norm):
        raise UsageError("Invalid model output. Use retrysift mine for exact matching.")
    return [float(x) / norm for x in row]


def clusters(texts: list[str], encoder: Encoder) -> list[tuple[list[str], float]]:
    texts = sorted(set(texts))
    vectors = [_normalized(v) for v in encoder(texts)]
    if len(vectors) != len(texts):
        raise UsageError("Incomplete model output. Use retrysift mine for exact matching.")
    groups: list[list[int]] = []
    scores: list[float] = []
    for i, v in enumerate(vectors):
        for j, group in enumerate(groups):
            worst = min(sum(a * b for a, b in zip(v, vectors[k], strict=True)) for k in group)
            if worst >= THRESHOLD:
                group.append(i)
                scores[j] = min(scores[j], worst)
                break
        else:
            groups.append([i])
            scores.append(1.0)
    return [([texts[i] for i in g], s) for g, s in zip(groups, scores, strict=True)]


def group_summaries(events: list[dict], encoder: Encoder) -> dict[PatternKey, dict]:
    buckets = defaultdict(set)
    for e in events:
        text = e["summary"]
        if e["server"] and e["tool"] and not e["family"] and text and safe_sentence(text) == text:
            buckets[identity(e)[:2]].add(text)
    result = {}
    for pair, values in sorted(buckets.items()):
        if len(values) < 2:
            continue
        # Bound pair comparisons. Any overflow retains its exact identity.
        for members, similarity in clusters(sorted(values)[:MAX_SENTENCES], encoder):
            if len(members) > 1:
                info = dict(
                    representative=(*pair, members[0]),
                    members=members,
                    threshold=THRESHOLD,
                    minimum_cosine=round(similarity, 5),
                )
                for text in members:
                    result[(*pair, text)] = info
    return result
