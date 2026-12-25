from contextlib import nullcontext
import json
from types import SimpleNamespace

import pytest

from finagent import evaluation
from finagent.verifier_evaluation import score


def test_locked_manifest_rejects_development_groups_even_with_different_subgroups(tmp_path):
    development = tmp_path / "development.json"
    development.write_text(json.dumps({"cases": [{"group": "common", "source_groups": ["dev-only"]}]}))
    lock = tmp_path / "locked.json"
    cases = [{"id": str(i), "group": "common", "source_groups": ["test-only"], "source_hashes": ["a" * 64]}
             for i in range(24)]
    lock.write_text(json.dumps({"split": "locked", "independent_review": True, "cases": cases}))
    with pytest.raises(ValueError, match="groups overlap"):
        evaluation.load_manifest(lock, development)


def test_locked_sources_require_each_annotated_hash(monkeypatch):
    actual = SimpleNamespace(id=12, content_hash="a" * 64)
    session = SimpleNamespace(execute=lambda *args: SimpleNamespace(all=lambda: [actual]))
    monkeypatch.setattr(evaluation, "SessionLocal", lambda: nullcontext(session))
    evaluation.check_locked_sources({"id": "x", "source_hashes": ["a" * 64]}, {"pinned_revision_ids": [12]})
    with pytest.raises(ValueError, match="does not match"):
        evaluation.check_locked_sources({"id": "x", "source_hashes": ["a" * 64, "b" * 64]}, {"pinned_revision_ids": [12]})


def test_verifier_keeps_joint_acceptance_separate_from_axis_accuracy():
    rows = [
        {"expected": (True, True), "decision": (True, True)},
        {"expected": (False, True), "decision": (False, False)},
        {"expected": (True, False), "decision": (True, True)},
    ]
    result = score(rows)
    assert result["scored"] == 3 and result["support_correct"] == 3 and result["relevance_correct"] == 1
    assert result["accepted"] == 2 and result["correct_accepts"] == 1 and result["false_accepts"] == 1
