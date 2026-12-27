"""Private, immutable results and exports bound to a verified account."""

import csv
import io
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from finagent.auth import Owner
from finagent.db import get_session
from finagent.investigations import run_output
from finagent.models import AnalysisRun, ReportFeedback
from finagent.schemas import ReportFeedbackIn
from finagent.us_scope import SOURCE_MODE

router = APIRouter()
Database = Annotated[Session, Depends(get_session)]


def owned_run(db: Session, owner: str, run_id: str, *, published: bool = False) -> AnalysisRun:
    run = db.scalar(select(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.owner_id == owner, AnalysisRun.source_mode == SOURCE_MODE))
    if run is None or (published and (run.status not in {"complete", "partial"} or not run.result)):
        raise HTTPException(404, "Report not found.")
    return run


def history(db: Session, owner: str, limit: int, offset: int, *, published: bool):
    statement = select(AnalysisRun).where(AnalysisRun.owner_id == owner, AnalysisRun.source_mode == SOURCE_MODE)
    if published:
        statement = statement.where(AnalysisRun.status.in_(["complete", "partial"]))
    rows = db.scalars(statement.order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc()).offset(offset).limit(limit))
    return [{
        "id": row.id, "request": row.request, "status": row.status, "created_at": row.created_at,
        "updated_at": row.updated_at, "attempts": row.attempts,
        "started_at": row.started_at, "finished_at": row.finished_at,
        "selected_period": row.result.get("selected_period") if row.result else None,
    } for row in rows]


@router.get("/v1/analysis-runs")
def list_runs(db: Database, owner: Owner, limit: Annotated[int, Query(ge=1, le=100)] = 30,
              offset: Annotated[int, Query(ge=0)] = 0):
    return history(db, owner, limit, offset, published=False)


@router.get("/v1/reports")
def list_reports(db: Database, owner: Owner, limit: Annotated[int, Query(ge=1, le=100)] = 30,
                 offset: Annotated[int, Query(ge=0)] = 0):
    return history(db, owner, limit, offset, published=True)


@router.get("/v1/reports/{report_id}")
def report_detail(report_id: str, db: Database, owner: Owner):
    return run_output(owned_run(db, owner, report_id, published=True))


@router.get("/v1/reports/{report_id}/trace")
def report_trace(report_id: str, db: Database, owner: Owner):
    return owned_run(db, owner, report_id, published=True).trace


@router.get("/v1/reports/{report_id}/citations/{citation_id}")
def report_citation(report_id: str, citation_id: str, db: Database, owner: Owner):
    report = owned_run(db, owner, report_id, published=True).result
    for fact in report["verified_facts"]:
        if citation_id == f"fact-{fact['id']}":
            return {"kind": "fact", **fact}
    for line in report.get("statement_evidence", []):
        if citation_id == line["citation_id"]:
            return {"kind": "statement", **line}
    for note in report["notes"]:
        passage = note["passage"]
        if citation_id == f"passage-{passage['passage_id']}":
            return {"kind": "passage", **passage, "quote": note["quote"]}
    raise HTTPException(404, "Citation not found.")


def spreadsheet_text(value) -> str:
    text = "" if value is None else str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def export_report(report: dict, request: dict) -> str:
    output = io.StringIO(newline="")
    fields = ["row_type", "mode", "primary_issuer", "peer_issuer", "baseline", "evidence_cutoff",
              "metric", "label", "value", "scale", "formula", "material_change", "citation_id",
              "source_value", "source_scale", "period_start", "period_end", "basis", "scope",
              "revision_id", "locator", "official_url", "content_hash", "quote", "gap_reason"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    common = dict(mode=request["mode"], primary_issuer=request["primary_issuer_id"],
                  peer_issuer=request.get("peer_issuer_id"), baseline=request.get("baseline"),
                  evidence_cutoff=report["evidence_cutoff"])

    def write(**row):
        # The finding and source values are normalized Decimal strings from
        # verified facts; all other text can originate in a public disclosure.
        writer.writerow({key: (str(value) if key in {"value", "source_value"} else spreadsheet_text(value))
                         for key, value in {**common, **row}.items()})

    facts = {fact["id"]: fact for fact in report["verified_facts"]}
    for finding in report["findings"]:
        for fact_id in finding["fact_ids"]:
            fact = facts[fact_id]
            write(row_type="finding", metric=finding["metric"], label=finding["label"],
                  value=finding["value"], scale=finding["scale"], formula=finding.get("formula"),
                  material_change=finding.get("material_change"), citation_id=f"fact-{fact_id}",
                  source_value=fact["value"], source_scale=fact["scale"], period_start=fact["period_start"],
                  period_end=fact["period_end"], basis=fact["basis"], scope=fact["scope"],
                  revision_id=fact["revision_id"], locator=fact["locator"], official_url=fact["official_url"],
                  content_hash=fact["content_hash"])
    for line in report.get("statement_evidence", []):
        write(row_type="statement", metric=line["metric"], label=f"{line['symbol']} {line['row_label']}",
              value=line["value"], scale=line["scale"], citation_id=line["citation_id"],
              source_value=line["value"], source_scale=line["scale"], period_start=line["period_start"],
              period_end=line["period_end"], basis=line["basis"], scope=line["scope"],
              revision_id=line["revision_id"], locator=line["locator"], official_url=line["official_url"],
              content_hash=line["content_hash"])
    for note in report["notes"]:
        passage = note["passage"]
        write(row_type="evidence", label=note["claim"], quote=note["quote"],
              citation_id=f"passage-{passage['passage_id']}", period_start=passage["period_start"],
              period_end=passage["period_end"], revision_id=passage["revision_id"],
              locator=passage["locator"], official_url=passage["official_url"], content_hash=passage["content_hash"])
    for gap in report["gaps"]:
        write(row_type="gap", metric=gap.get("metric"), label=" ".join(filter(None, [gap.get("symbol"), gap.get("slot")])),
              period_start=gap.get("start"), period_end=gap.get("end"), gap_reason=gap["reason"])
    return output.getvalue()


@router.get("/v1/reports/{report_id}/export.csv")
def report_export(report_id: str, db: Database, owner: Owner):
    run = owned_run(db, owner, report_id, published=True)
    return Response(export_report(run.result, run.request), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="finagent-{run.id}.csv"',
                             "Cache-Control": "private, no-store"})


@router.post("/v1/reports/{report_id}/feedback", status_code=201)
def submit_feedback(report_id: str, feedback: ReportFeedbackIn, db: Database, owner: Owner):
    run = owned_run(db, owner, report_id, published=True)
    if feedback.finding_index is not None and feedback.finding_index >= len(run.result["findings"]):
        raise HTTPException(422, "Finding does not exist.")
    message = feedback.message.strip()
    if len(message) < 3:
        raise HTTPException(422, "Enter a specific correction.")
    record = ReportFeedback(run_id=run.id, owner_id=owner, finding_index=feedback.finding_index,
                            message=message, created_at=datetime.now(timezone.utc))
    db.add(record)
    db.commit()
    return {"id": record.id, "status": "recorded"}
