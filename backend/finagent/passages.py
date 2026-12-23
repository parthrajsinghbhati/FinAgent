"""Index and retrieve bounded, cited passages from pinned official documents."""

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup
from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from finagent.models import EvidenceRevision, Filing, Passage

INDEX_VERSION = "filing-text-v4"
XBRL = "{http://www.xbrl.org/2003/instance}"
STOP = {"what", "why", "how", "the", "was", "were", "and", "for", "with", "this", "that", "from", "does", "did", "are", "say", "company", "financial", "results", "change", "changed", "changes", "disclosure", "disclosures", "explain", "explains", "compare", "comparison"}


@dataclass(frozen=True)
class ExtractedPassage:
    locator: str
    section: str
    text: str
    start: date
    end: date


def clean_text(value: str) -> str:
    return " ".join(value.split())


def is_boilerplate(text: str) -> bool:
    return bool(re.search(
        r"forward[- ]looking statements|certain statements in this release|"
        r"risks and uncertainties|safe harbor|our ability to attract and retain|"
        r"true and fair view|responsibility of the company.s board of directors|"
        r"review conducted in accordance|independent auditor.s report|material misstatement|"
        r"going concern basis of accounting|conclude on the appropriateness|"
        r"we have audited|evaluate the appropriateness|evaluate the overall presentation|"
        r"auditors? responsibility|auditors? responsibilities|audit opinion|audit evidence|"
        r"total comprehensive income for the period \(comprising profit",
        text, re.IGNORECASE,
    ))


def chunks(value: str):
    words = clean_text(value).split()
    if len(words) < 12 or is_boilerplate(value):
        return
    buffer = []
    length = 0
    for word in words:
        if buffer and (length + len(word) + 1 > 1050 or len(buffer) >= 145):
            yield " ".join(buffer)
            buffer, length = [], 0
        buffer.append(word)
        length += len(word) + 1
    if len(buffer) >= 5:
        yield " ".join(buffer)


def extract_passages(raw: bytes, provider: str, start: date, end: date) -> list[ExtractedPassage]:
    result = []
    if provider == "edgar":
        soup = BeautifulSoup(raw, "html.parser")
        for index, element in enumerate(soup.find_all(["p", "div", "td"])):
            if element.find(["p", "div", "table", "td"]):
                continue
            text = clean_text(element.get_text(" ", strip=True))
            if len(text) < 100 or len(re.findall(r"[A-Za-z]{3,}", text)) < 12:
                continue
            for part, chunk in enumerate(chunks(text)):
                result.append(ExtractedPassage(f"html:{element.name}:{index}:chunk:{part}", "Filing paragraph", chunk, start, end))
            if len(result) >= 250:
                break
    elif provider == "nse":
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return []
        contexts = {el.get("id"): el for el in root.findall(XBRL + "context")}
        for index, element in enumerate(root):
            tag = element.tag.split("}")[-1]
            if not ("TextBlock" in tag or "NotesOn" in tag or "Explanatory" in tag):
                continue
            context_id = element.get("contextRef")
            context = contexts.get(context_id)
            if context is None:
                continue
            try:
                period_start = date.fromisoformat(context.findtext(f"{XBRL}period/{XBRL}startDate"))
                period_end = date.fromisoformat(context.findtext(f"{XBRL}period/{XBRL}endDate"))
            except (ValueError, TypeError):
                continue
            if (period_start, period_end) != (start, end):
                continue
            text = BeautifulSoup(element.text or "", "html.parser").get_text(" ", strip=True)
            for part, chunk in enumerate(chunks(text)):
                result.append(ExtractedPassage(
                    f"xbrl:{tag};context:{context_id};element:{index};chunk:{part}",
                    tag[:160], chunk, start, end,
                ))
            if len(result) >= 250:
                break
    return result[:250]


def source_integrity(revision: EvidenceRevision) -> bool:
    return bool(revision.raw_document and hashlib.sha256(revision.raw_document).hexdigest() == revision.content_hash)


def index_revision(db: Session, revision: EvidenceRevision, filing: Filing, start: date, end: date) -> int:
    if revision.source_mode == "fixture" or revision.reporting_period_end != end or not source_integrity(revision):
        return 0
    existing = db.scalar(select(func.count()).select_from(Passage).where(
        Passage.revision_id == revision.id, Passage.index_version == INDEX_VERSION,
        Passage.period_start == start, Passage.period_end == end,
    ))
    if existing:
        return existing
    passages = extract_passages(revision.raw_document, filing.provider, start, end)
    if not passages:
        return 0
    db.execute(insert(Passage).values([
        {
            "revision_id": revision.id, "index_version": INDEX_VERSION, "locator": item.locator,
            "section": item.section, "passage_text": item.text, "period_start": item.start, "period_end": item.end,
        }
        for item in passages
    ]).on_conflict_do_nothing())
    return len(passages)


def search_terms(question: str, widened: bool = False) -> str:
    terms = [
        token for token in re.findall(r"[a-z]{3,}", question.lower()) if token not in STOP
    ]
    if widened:
        terms.extend(["revenue", "profit", "earnings", "margin", "segment", "demand", "expense", "management", "growth", "notes"])
    return " OR ".join(dict.fromkeys(terms[:18])) or "revenue OR profit OR growth"


def retrieve_passages(
    db: Session, issuer_ids: list[str], revision_ids: list[int], start: date, end: date,
    question: str, *, widened: bool = False,
) -> list[dict]:
    if not revision_ids:
        return []
    query = func.websearch_to_tsquery(literal_column("'english'::regconfig"), search_terms(question, widened))
    rank = func.ts_rank_cd(Passage.search_vector, query)
    results = []
    parsed = {}
    for issuer_id in issuer_ids:
        statement = (
            select(Passage, EvidenceRevision, Filing, rank.label("rank"))
            .join(EvidenceRevision, Passage.revision_id == EvidenceRevision.id)
            .join(Filing, EvidenceRevision.filing_id == Filing.id)
            .where(
                Filing.issuer_id == issuer_id, Passage.revision_id.in_(revision_ids),
                Passage.index_version == INDEX_VERSION, Passage.period_start == start,
                Passage.period_end == end, Passage.search_vector.op("@@")(query),
            )
            .order_by(rank.desc(), Filing.accepted_at.desc(), Passage.id.asc())
            .limit(10 if widened else 5)
        )
        seen = set()
        for passage, revision, filing, score in db.execute(statement):
            if passage.passage_text in seen:
                continue
            if revision.id not in parsed:
                parsed[revision.id] = {
                    item.locator: item.text for item in extract_passages(revision.raw_document, filing.provider, start, end)
                } if source_integrity(revision) else {}
            if parsed[revision.id].get(passage.locator) != passage.passage_text:
                continue
            seen.add(passage.passage_text)
            results.append({
                "passage_id": passage.id, "issuer_id": issuer_id, "revision_id": revision.id,
                "text": passage.passage_text, "section": passage.section,
                "locator": passage.locator, "official_url": filing.official_url,
                "provider": filing.provider, "content_hash": revision.content_hash,
                "period_start": start.isoformat(), "period_end": end.isoformat(), "rank": float(score),
            })
            if len(seen) >= 3:
                break
    return results
