from contextlib import nullcontext
from datetime import date
import httpx
from pydantic import SecretStr

from finagent import agent_graph, agent_models
from finagent.agent_models import ClaimProposal, validate_proposals
from finagent.passages import extract_passages
from finagent.schemas import InvestigationRequest


def test_quote_validation_requires_pinned_passage_and_verbatim_support():
    passage = {"passage_id": 1, "text": "Revenue includes service contracts and the filing reports an increase in employee benefit expenses."}
    valid = ClaimProposal(passage_id=1, quote=passage["text"], claim="The filing reports higher employee benefit expenses.")
    fabricated = ClaimProposal(passage_id=1, quote="An invented quote claims revenue doubled.", claim="Revenue doubled.")
    external = ClaimProposal(passage_id=99, quote=passage["text"], claim="Unpinned evidence.")
    result = validate_proposals([fabricated, external, valid], [passage])
    assert len(result) == 1 and result[0]["passage"]["passage_id"] == 1
    assert result[0]["quote"] == passage["text"]


def test_jev_rejects_below_threshold(monkeypatch):
    monkeypatch.setattr(agent_models.settings, "groq_api_key", None)
    monkeypatch.setattr(agent_models.settings, "typesafe_api_key", SecretStr("test-only"))
    monkeypatch.setattr(agent_models.settings, "jev_enabled", True)
    monkeypatch.setattr(agent_models, "judge_proposals", lambda *_: [
        {"model": "jev-test", "support": 0.92, "relevance": 0.2}
    ])
    passage = {"passage_id": 1, "text": "Official filing note includes a discussion of a tax provision and associated accounting expenses."}
    accepted, rejected, _ = agent_models.evidence_notes("Why did revenue change?", [passage])
    assert not accepted and rejected[0]["reason"] == "jev_below_threshold"


def test_jev_timeout_preserves_the_attributed_excerpt(monkeypatch):
    monkeypatch.setattr(agent_models.settings, "groq_api_key", SecretStr("test-only"))
    monkeypatch.setattr(agent_models.settings, "typesafe_api_key", SecretStr("test-only"))
    monkeypatch.setattr(agent_models.settings, "jev_enabled", True)
    text = "Official filing notes a change in employee benefit expenses during the quarter."
    proposal = ClaimProposal(passage_id=1, quote=text, claim="Employee benefit expenses increased.")
    monkeypatch.setattr(agent_models, "groq_structured", lambda *_: agent_models.ClaimBatch(claims=[proposal]))

    def timeout(*_):
        raise httpx.ReadTimeout("provider unavailable")

    monkeypatch.setattr(agent_models, "judge_proposals", timeout)
    accepted, rejected, mode = agent_models.evidence_notes("What changed?", [{"passage_id": 1, "issuer_id": "issuer", "text": text}])
    assert mode == "jev_unavailable" and not rejected
    assert accepted[0]["claim"] == text
    assert accepted[0]["verification"] == "verified_excerpt" and accepted[0]["judge"] is None


def test_nse_passage_retrieval_keeps_exact_period():
    raw = b"""<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:s="http://www.sebi.gov.in/xbrl/2026-01-31/in-capmkt">
    <xbrli:context id="quarter"><xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
    <xbrli:context id="half"><xbrli:period><xbrli:startDate>2026-04-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
    <s:DisclosureOfNotesOnFinancialResultsExplanatoryTextBlock contextRef="quarter">The company reports a change in the provision for expected credit losses in the current quarter.</s:DisclosureOfNotesOnFinancialResultsExplanatoryTextBlock>
    <s:DisclosureOfNotesOnFinancialResultsExplanatoryTextBlock contextRef="half">The half year report includes different dates and should be excluded from the selected quarter.</s:DisclosureOfNotesOnFinancialResultsExplanatoryTextBlock>
    </xbrli:xbrl>"""
    result = extract_passages(raw, "nse", date(2026, 7, 1), date(2026, 9, 30))
    assert len(result) == 1 and "context:quarter" in result[0].locator


def test_graph_recovers_wrong_period_with_bounded_exact_lookup(monkeypatch):
    target = {"key": "first:revenue:baseline", "issuer_id": "first", "symbol": "FIRST",
              "metric": "revenue", "slot": "baseline", "start": "2025-07-01", "end": "2025-09-30",
              "period_type": "quarter", "expected_id": 2, "known_gap": None}
    plan = {
        "cutoff": "2026-12-01T00:00:00+00:00",
        "selected_period": {"period_start": "2026-07-01", "period_end": "2026-09-30", "period_type": "quarter"},
        "issuer_ids": ["first"], "symbols": {"first": "FIRST"},
        "pinned_revision_ids": [1], "narrative_revision_ids": [],
        "targets": [target], "recipes": [{"metric": "revenue", "label": "verified",
            "kind": "level", "value": "10", "scale": "crore", "requires": [target["key"]], "formula": None}],
        "intake": [], "comparison_gaps": [],
    }

    class Sessions:
        def __call__(self):
            return nullcontext(None)

        def begin(self):
            return nullcontext(None)

    monkeypatch.setattr(agent_graph, "SessionLocal", Sessions())
    monkeypatch.setattr(agent_graph, "prepare_goal", lambda *_: plan)
    monkeypatch.setattr(agent_graph, "fact_candidates", lambda *_, exact: {target["key"]: 2 if exact else 1})
    monkeypatch.setattr(agent_graph, "verify_candidate", lambda db,t,candidate,pins,parsed: ({"id": 2}, None) if candidate == 2 else (None, "period_mismatch"))
    monkeypatch.setattr(agent_graph, "retrieve_passages", lambda *_, **__: [])
    monkeypatch.setattr(agent_graph, "evidence_notes", lambda *_: ([], [], "no_eligible_passages"))
    monkeypatch.setattr(agent_graph, "choose_action", lambda allowed, *_: (allowed[0] if allowed else "stop", "test", "deterministic"))
    graph = agent_graph.build_graph()
    state = graph.invoke({"run_id": "", "request": {"question": "Revenue?"}, "source_mode": "fixture", "trace": []})
    report = state["report"]
    assert report["status"] == "partial" and report["retries"] == 2
    assert report["findings"][0]["fact_ids"] == [2]
    assert any(item.get("action") == "exact_facts" for item in report["trace"])
    assert any(outcome["reason"] == "period_mismatch" for item in report["trace"] for outcome in item.get("outcomes", []))


def test_edgar_disclaimer_is_excluded_but_note_is_indexed():
    raw = b"""<html><p>Certain statements in this release relate to future revenue growth and include risks and uncertainties which may affect performance.</p>
    <table><tr><td>During the quarter the group recognized additional employee benefit expenses due to an increase in compensation.</td></tr></table></html>"""
    result = extract_passages(raw, "edgar", date(2026, 7, 1), date(2026, 9, 30))
    assert len(result) == 1
    assert "employee benefit expenses" in result[0].text


def test_question_asking_for_a_reason_requires_causal_evidence():
    state = {
        "run_id": "", "request": {"question": "What was the reason for higher profit?"},
        "cutoff": "2026-12-01T00:00:00+00:00", "selected_period": {}, "pinned_revision_ids": [1],
        "targets": [], "recipes": [{"requires": ["profit"]}], "verified": {"profit": {"id": 1}},
        "gaps": {}, "trace": [], "retries": 0, "note_mode": "jev",
    }
    related = "The filing reports higher profit attributable to owners."
    causal = "Profit rose because the company reduced its borrowing expenses."
    state["notes"] = [{"verification": "jev_supported", "quote": related, "claim": related}]
    partial = agent_graph.finalize(state)["report"]
    assert partial["status"] == "partial"
    assert {"reason": "no_verified_causal_explanation"} in partial["gaps"]

    state["notes"] = [{"verification": "jev_supported", "quote": causal, "claim": causal}]
    complete = agent_graph.finalize(state)["report"]
    assert complete["status"] == "complete"
    assert complete["gaps"] == []
