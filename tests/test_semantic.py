# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

import math
import os
import sys
from pathlib import Path

import pytest
from conftest import run
from test_mining import call, unit

from retrysift import mining, semantic, store


def build_units():
    return [
        unit(call(1, family=None, summary=text), uid=str(i))
        for i, text in enumerate(
            ["database locked", "the database is locked", "permission denied", "database locked"]
        )
    ]


def test_normalized_complete_link_avoids_chaining():
    def encode(texts):
        assert texts == ["a", "b", "c"]
        return [(10 * math.cos(angle), 10 * math.sin(angle)) for angle in (0, 0.4, 0.8)]

    groups = semantic.clusters(["b", "c", "a"], encode)
    assert [members for members, _ in groups] == [["a", "b"], ["c"]]
    assert groups[0][1] == pytest.approx(math.cos(0.4))


def test_fixed_vectors_preserve_boundaries_and_outliers():
    units = build_units()
    units += [
        unit(call(1, summary="database locked"), uid="family"),
        unit(call(1, family=None, summary="CANARY secret"), uid="unsafe"),
        unit(call(1, family=None, summary="database locked"), uid="new", server="other"),
        unit(call(1, family=None, summary="database locked", tool="other"), uid="tool"),
    ]

    def encode(texts):
        assert texts == ["database locked", "permission denied", "the database is locked"]
        return [(1, 0), (0, 1), (0.99, 0.01)]

    m = mining.analyze(units, 1, encode)
    assert m["semantic_groups"] == 1 and len(m["patterns"]) == 6
    p = m["patterns"][0]
    assert p["affected"] == 3 and p["semantic"]["minimum_cosine"] > 0.99
    assert len(p["evidence"]) == 3 and p["family"] is None
    assert mining.analyze(units)["patterns"][0]["affected"] == 2


def test_missing_summaries_never_embed():
    units = [unit(call(1, family=None)), unit(call(1), uid="b")]

    def forbidden(texts):
        pytest.fail("metadata was embedded")

    assert mining.analyze(units, 1, forbidden) == mining.analyze(units)


def test_missing_weights_and_mode_errors(tmp_path):
    for flags in (
        ["--semantic"],
        ["--model-dir", tmp_path],
        ["--semantic", "--model-dir", tmp_path],
    ):
        p = run("mine", *flags, check=False)
        assert p.returncode == 2 and b"retrysift mine" in p.stderr and not p.stdout


def test_unsafe_modules_rejected(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    (tmp_path / "modules.json").write_text('[{"path":"", "type":"external.Bad"}]')
    (tmp_path / "model.safetensors").touch()
    with pytest.raises(store.UsageError):
        semantic.load(tmp_path)


@pytest.mark.real_model
@pytest.mark.timeout(90)
def test_offline_bge(monkeypatch, db, capsys):
    path = os.environ.get("RETRYSIFT_MODEL_DIR")
    if not path:
        pytest.skip("Set RETRYSIFT_MODEL_DIR to a local BGE directory.")
    import json
    import socket

    from retrysift.cli import main

    def blocked(*args, **kwargs):
        pytest.fail("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    for i, u in enumerate(build_units()):
        cid = str(i)
        store.register(db, cid, None, "docs", "redacted", 1)
        store.request(db, cid, 1, "a", "fetch_docs", 2, 2, "no arguments")
        store.response(
            db,
            cid,
            1,
            3,
            3,
            "tool_error",
            None,
            u["connections"][0]["calls"][0]["response_summary"],
        )
        store.close_connection(db, cid, 4, 0, True)
    assert main(["mine", "--semantic", "--model-dir", str(Path(path)), "--json"]) == 0
    m = json.loads(capsys.readouterr().out)["scopes"][1]
    assert m["semantic_groups"] == 1 and m["patterns"][0]["affected"] == 3
    assert os.environ["HF_HUB_OFFLINE"] == os.environ["HF_HUB_DISABLE_TELEMETRY"] == "1"
