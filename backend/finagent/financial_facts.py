"""Convert stored financial facts into their cited API representation."""

from finagent.models import EvidenceRevision, Fact, Filing
from finagent.schemas import FactOut


def fact_output(fact: Fact, revision: EvidenceRevision, filing: Filing) -> FactOut:
    return FactOut(
        id=fact.id, metric=fact.metric,
        period_start=fact.period_start, period_end=fact.period_end, period_type=fact.period_type,
        value=format(fact.value, "f"), currency=fact.currency, scale=fact.scale,
        basis=fact.basis, scope=fact.scope, row_label=fact.row_label, raw_value=fact.raw_value,
        definition=fact.definition, locator=fact.locator, source_mode=revision.source_mode,
        official_url=filing.official_url, provider=filing.provider, document_url=filing.document_url,
        accession=filing.accession, exhibit=filing.exhibit, revision_id=revision.id,
        content_hash=revision.content_hash, accepted_at=filing.accepted_at, fetched_at=revision.fetched_at,
    )
