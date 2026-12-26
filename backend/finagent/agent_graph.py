"""Bounded LangGraph investigation with source verification and RAG."""

import re
from datetime import date, datetime, timezone
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select, update

from finagent.agent_goal import prepare_goal
from finagent.agent_models import choose_action, evidence_notes, groq_available, jev_available
from finagent.db import SessionLocal
from finagent.models import AnalysisRun, EvidenceRevision, Filing
from finagent.passages import index_revision, retrieve_passages
from finagent.verification import fact_candidates, verify_candidate


class InvestigationState(TypedDict, total=False):
    run_id: str
    request: dict
    source_mode: str
    trace: list[dict]
    cutoff: str
    selected_period: dict
    issuer_ids: list[str]
    symbols: dict
    pinned_revision_ids: list[int]
    narrative_revision_ids: list[int]
    targets: list[dict]
    recipes: list[dict]
    intake: list[dict]
    comparison_gaps: list[dict]
    statement_evidence: list[dict]
    candidates: dict[str, int | None]
    verified: dict[str, dict]
    gaps: dict[str, str]
    passages: list[dict]
    notes: list[dict]
    rejected_notes: list[dict]
    note_mode: str
    notes_dirty: bool
    actions_used: list[str]
    retries: int
    retry_budget: int
    prepared_plan: dict
    action: str
    report: dict


def event(state, node, message, **fields):
    return {"step": len(state.get("trace", [])) + 1, "node": node, "message": message,
            "at": datetime.now(timezone.utc).isoformat(), **fields}


def record(state, node, message, **fields):
    trace = [*state.get("trace", []), event(state, node, message, **fields)]
    if state.get("run_id"):
        with SessionLocal.begin() as db:
            db.execute(update(AnalysisRun).where(AnalysisRun.id == state["run_id"]).values(progress=node, trace=trace, updated_at=datetime.now(timezone.utc)))
    return trace


def prepare(state: InvestigationState):
    plan = state.get("prepared_plan") or prepare_goal(state["request"], state["source_mode"])
    trace = record(state, "prepare", "Pinned eligible official evidence and calculated comparison targets.",
                   revision_count=len(plan["pinned_revision_ids"]), target_count=len(plan["targets"]),
                   intake=plan["intake"])
    return {**plan, "trace": trace, "verified": {}, "gaps": {}, "actions_used": [], "retries": 0,
            "notes": [], "rejected_notes": [], "note_mode": "pending"}


def dates(state):
    selected = state["selected_period"]
    return date.fromisoformat(selected["period_start"]), date.fromisoformat(selected["period_end"])


def retrieve(state: InvestigationState):
    start, end = dates(state)
    with SessionLocal.begin() as db:
        count = 0
        for revision_id in state["narrative_revision_ids"]:
            revision = db.get(EvidenceRevision, revision_id)
            filing = db.get(Filing, revision.filing_id)
            count += index_revision(db, revision, filing, start, end)
        candidates = fact_candidates(db, state["targets"], state["pinned_revision_ids"], exact=False)
        passages = retrieve_passages(
            db, state["issuer_ids"], state["narrative_revision_ids"], start, end, state["request"]["question"],
        )
    trace = record(state, "retrieve", "Retrieved metric candidates and relevant filing passages using PostgreSQL full-text search.",
                   indexed_passages=count, retrieved_facts=sum(value is not None for value in candidates.values()),
                   retrieved_passages=len(passages))
    return {"candidates": candidates, "passages": passages, "notes_dirty": True, "trace": trace}


def validate(state: InvestigationState):
    verified, gaps = dict(state["verified"]), dict(state["gaps"])
    outcomes = []
    with SessionLocal() as db:
        parsed = {}
        for target in state["targets"]:
            key = target["key"]
            if key not in state["candidates"] or key in verified:
                continue
            candidate_id = state["candidates"][key]
            value, reason = verify_candidate(db, target, candidate_id, state["pinned_revision_ids"], parsed)
            if value:
                verified[key] = value
                gaps.pop(key, None)
            else:
                gaps[key] = reason
            outcomes.append({"target": key, "candidate_fact_id": candidate_id,
                             "status": "verified" if value else "rejected", "reason": reason,
                             "requested_period": [target["start"], target["end"]]})
    notes, rejected, note_mode = state["notes"], state["rejected_notes"], state["note_mode"]
    if state["notes_dirty"]:
        new_notes, new_rejected, note_mode = evidence_notes(state["request"]["question"], state["passages"])
        notes = list({item["passage"]["passage_id"]: item for item in [*notes, *new_notes]}.values())[:6]
        rejected = [*rejected, *new_rejected]
    trace = record(state, "verify", "Checked issuer, exact reporting dates, accepted fact selection, and original document hashes and locators.",
                   verified_count=len(verified), unresolved_count=len(gaps), outcomes=outcomes,
                   verified_notes=len(notes), note_mode=note_mode, jev_rejected=rejected)
    return {"verified": verified, "gaps": gaps, "notes": notes, "rejected_notes": rejected,
            "note_mode": note_mode, "notes_dirty": False, "trace": trace}


def decide(state: InvestigationState):
    allowed = []
    if state["retries"] < state.get("retry_budget", 2):
        if state["gaps"] and "exact_facts" not in state["actions_used"]:
            allowed.append("exact_facts")
        if (not state["notes"] or state["rejected_notes"]) and "notes" not in state["actions_used"]:
            allowed.append("notes")
    unresolved = [
        {"metric": target["metric"], "issuer": target["symbol"], "start": target["start"],
         "end": target["end"], "reason": state["gaps"][target["key"]]}
        for target in state["targets"] if target["key"] in state["gaps"]
    ]
    action, reason, controller = choose_action(allowed, unresolved, bool(state["notes"]))
    trace = record(state, "decide", reason, action=action, controller=controller,
                   searches_used=state["retries"], allowed_actions=allowed)
    return {"action": action, "trace": trace}


def retry(state: InvestigationState):
    action = state["action"]
    start, end = dates(state)
    candidates = {}
    passages = state["passages"]
    with SessionLocal() as db:
        if action == "exact_facts":
            unresolved = [target for target in state["targets"] if target["key"] in state["gaps"]]
            candidates = fact_candidates(db, unresolved, state["pinned_revision_ids"], exact=True)
        elif action == "notes":
            passages = retrieve_passages(
                db, state["issuer_ids"], state["narrative_revision_ids"], start, end,
                state["request"]["question"], widened=True,
            )
    trace = record(state, "retry", "Executed a bounded targeted evidence lookup.",
                   action=action, attempt=state["retries"] + 1,
                   targets=list(candidates), retrieved_passages=len(passages))
    return {"retries": state["retries"] + 1, "actions_used": [*state["actions_used"], action],
            "candidates": candidates, "passages": passages, "notes_dirty": action == "notes", "trace": trace}


EXPLANATION_QUESTION = re.compile(r"\b(why|explain\w*|driv(?:er|ers|e|es|ing)|drove|caus\w*|reasons?)\b", re.I)
CAUSAL_LANGUAGE = re.compile(r"\b(due to|because|driven by|was attributable to|were attributable to|resulted from|as a result of|contributed to)\b", re.I)


def finalize(state: InvestigationState):
    verified = state["verified"]
    findings = []
    for recipe in state["recipes"]:
        if all(key in verified for key in recipe["requires"]):
            findings.append({
                **{key: value for key, value in recipe.items() if key != "requires"},
                "fact_ids": list(dict.fromkeys(verified[key]["id"] for key in recipe["requires"])),
            })
    gaps = [
        {**target, "reason": state["gaps"].get(target["key"], "not_verified")}
        for target in state["targets"] if target["key"] not in verified
    ]
    gaps.extend(state.get("comparison_gaps", []))
    if not state["notes"]:
        gaps.append({"reason": "no_verified_explanatory_passage"})
    elif EXPLANATION_QUESTION.search(state["request"]["question"]):
        if not any(note["verification"] == "jev_supported" and CAUSAL_LANGUAGE.search(note["quote"])
                   and CAUSAL_LANGUAGE.search(note["claim"]) for note in state["notes"]):
            gaps.append({"reason": "no_verified_causal_explanation"})
    if state["note_mode"] == "jev_unavailable":
        gaps.append({"reason": "jev_unavailable"})
    statement_evidence = state.get("statement_evidence", [])
    status = "complete" if not gaps else "partial" if findings or statement_evidence else "failed"
    trace = record(state, "finalize", f"Investigation {status}; published only findings with verified input facts and source-backed notes.",
                   finding_count=len(findings), gap_count=len(gaps), retries=state["retries"])
    report = {
        "run_id": state["run_id"], "status": status, "selected_period": state["selected_period"],
        "evidence_cutoff": state["cutoff"], "pinned_revision_ids": state["pinned_revision_ids"],
        "findings": findings, "statement_evidence": statement_evidence, "verified_facts": list({fact["id"]: fact for fact in verified.values()}.values()),
        "notes": state["notes"], "gaps": gaps, "trace": trace, "retries": state["retries"],
        "retrieval": "postgresql_full_text", "note_mode": state["note_mode"],
        "groq_configured": groq_available(), "jev_configured": jev_available(),
    }
    return {"report": report, "trace": trace}


def build_graph(checkpointer=None):
    graph = StateGraph(InvestigationState)
    for name, node in (("prepare", prepare), ("retrieve", retrieve), ("verify", validate),
                       ("decide", decide), ("retry", retry), ("finalize", finalize)):
        graph.add_node(name, node)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "retrieve")
    graph.add_edge("retrieve", "verify")
    graph.add_edge("verify", "decide")
    graph.add_conditional_edges("decide", lambda state: "finalize" if state["action"] == "stop" else "retry",
                                {"finalize": "finalize", "retry": "retry"})
    graph.add_edge("retry", "verify")
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=checkpointer)
