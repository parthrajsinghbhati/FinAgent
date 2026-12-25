"""Repeatable development/locked benchmark for the fixed and adaptive graph."""

import argparse
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import re
from statistics import median, quantiles
from time import perf_counter

from sqlalchemy import select

from finagent.agent_goal import prepare_goal
from finagent.agent_graph import build_graph
from finagent.config import settings
from finagent.db import SessionLocal
from finagent.models import EvidenceRevision
from finagent.schemas import InvestigationRequest

DEFAULT_MANIFEST = Path(__file__).resolve().parents[1] / "evaluation" / "development.json"


def load_manifest(path: Path, development: Path = DEFAULT_MANIFEST) -> dict:
    manifest = json.loads(path.read_text())
    cases = manifest["cases"]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Evaluation cases must have unique IDs.")
    if manifest["split"] == "locked":
        dev = json.loads(development.read_text())
        if len(cases) < 24 or not manifest.get("independent_review"):
            raise ValueError("A locked release benchmark needs 24 or more independently reviewed cases.")
        dev_groups = {source for case in dev["cases"] for source in [case["group"], *case.get("source_groups", [])]}
        locked_groups = {source for case in cases for source in [case["group"], *case.get("source_groups", [])]}
        if dev_groups & locked_groups:
            raise ValueError("Development and locked evidence groups overlap.")
        for case in cases:
            hashes = case.get("source_hashes")
            if (not isinstance(hashes, list) or not hashes
                    or any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value) for value in hashes)):
                raise ValueError("Locked cases must identify the immutable source document hashes.")
    return manifest


def check_locked_sources(case: dict, plan: dict) -> None:
    revision_ids = set(plan["pinned_revision_ids"])
    with SessionLocal() as db:
        rows = db.execute(select(EvidenceRevision.id, EvidenceRevision.content_hash).where(
            EvidenceRevision.id.in_(revision_ids),
        )).all()
    if {row.id for row in rows} != revision_ids or {row.content_hash for row in rows} != set(case["source_hashes"]):
        raise ValueError(f"Locked case {case['id']} does not match its annotated source snapshot.")


def finding_key(finding: dict) -> str:
    # Fixture-only labels are unique. A locked multi-metric case should qualify
    # every label with the canonical metric.
    return finding["metric"] + "|" + finding["label"]


def score_report(case: dict, report: dict) -> dict:
    qualified = {finding_key(finding): finding for finding in report["findings"]}
    simple = {finding["label"]: finding for finding in report["findings"]}
    expected = case["expected"]
    matched = {}
    correct = 0
    for label, value in expected.items():
        finding = qualified.get(label) if "|" in label else simple.get(label)
        if finding:
            matched[label] = finding
            correct += Decimal(finding["value"]) == Decimal(value)
    facts = {fact["id"]: fact for fact in report["verified_facts"]}
    pinned = set(report["pinned_revision_ids"])
    citations = [facts.get(fid) for finding in report["findings"] for fid in finding["fact_ids"]]
    citation_ok = sum(bool(fact and fact["revision_id"] in pinned and fact["official_url"] and fact["locator"]) for fact in citations)
    material = case.get("expected_material", [])
    gaps = {gap["reason"] for gap in report["gaps"]}
    expected_gaps = set(case.get("required_gaps", []))
    unexpected = set(qualified if any("|" in key for key in expected) else simple) - set(expected)
    expected_hashes = set(case.get("source_hashes", []))
    actual_hashes = {fact["content_hash"] for fact in facts.values()}
    return {
        "expected": len(expected), "published": len(report["findings"]), "matched": len(matched),
        "correct": correct, "unexpected": sorted(unexpected),
        "citations": len(citations), "valid_citations": citation_ok,
        "material_expected": len(material),
        "material_found": sum(bool(matched.get(key, {}).get("material_change")) for key in material),
        "required_gaps": sorted(expected_gaps), "missing_gaps": sorted(expected_gaps - gaps),
        "source_hash_match": not expected_hashes or actual_hashes <= expected_hashes,
        "retries": report["retries"], "notes_for_independent_review": len(report["notes"]),
    }


def summarize(rows: list[dict]) -> dict:
    latency = [row["seconds"] for row in rows]
    totals = {key: sum(row[key] for row in rows) for key in
              ("expected", "published", "matched", "correct", "citations", "valid_citations",
               "material_expected", "material_found", "notes_for_independent_review")}
    return {
        "scenarios": len(rows), **totals,
        "coverage": f"{totals['correct']}/{totals['expected']}",
        "numeric_accuracy": f"{totals['correct']}/{totals['published']}",
        "citation_accuracy": f"{totals['valid_citations']}/{totals['citations']}",
        "material_recall": f"{totals['material_found']}/{totals['material_expected']}",
        "missing_gap_cases": sum(bool(row["missing_gaps"]) for row in rows),
        "unexpected_finding_cases": sum(bool(row["unexpected"]) for row in rows),
        "source_hash_mismatch_cases": sum(not row["source_hash_match"] for row in rows),
        "p50_seconds": round(median(latency), 3),
        "p95_seconds": round(quantiles(latency, n=20, method="inclusive")[-1] if len(latency) > 1 else latency[0], 3),
    }


def evaluate(manifest: dict, hosted_models: bool = False) -> dict:
    variants = [("fixed", 0, False), ("adaptive", 2, False)]
    if hosted_models:
        variants.append(("adaptive_jev", 2, True))
    original = (settings.groq_api_key, settings.jev_enabled)
    results = defaultdict(list)
    try:
        if not hosted_models:
            settings.groq_api_key = None
        for case in manifest["cases"]:
            request = InvestigationRequest.model_validate(case["goal"]).model_dump(mode="json")
            # The exact same pinned corpus and recipes are reused for all variants.
            plan = prepare_goal(request, manifest["source_mode"])
            if manifest["split"] == "locked":
                check_locked_sources(case, plan)
            for label, budget, judge in variants:
                settings.jev_enabled = judge
                started = perf_counter()
                report = build_graph().invoke({
                    "run_id": "", "request": request, "source_mode": manifest["source_mode"],
                    "trace": [], "prepared_plan": plan, "retry_budget": budget,
                })["report"]
                row = score_report(case, report)
                row.update(id=case["id"], mode=request["mode"], seconds=perf_counter() - started)
                results[label].append(row)
    finally:
        settings.groq_api_key, settings.jev_enabled = original
    return {
        "manifest": manifest["name"], "split": manifest["split"],
        "independent_filing_groups": len({case["group"] for case in manifest["cases"]}),
        "hosted_models_enabled": hosted_models,
        "variants": {
            name: {"overall": summarize(rows), "by_mode": {
                mode: summarize([row for row in rows if row["mode"] == mode])
                for mode in sorted({row["mode"] for row in rows})
            }, "cases": rows}
            for name, rows in results.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--hosted-models", action="store_true", help="Explicitly enable paid provider calls.")
    args = parser.parse_args()
    report = evaluate(load_manifest(args.manifest), args.hosted_models)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
