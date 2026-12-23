# FinAgent Delta evaluation and release plan

FinAgent Delta is ready for a pilot when both comparison modes work from automatically fetched official sources and a reader can reproduce the results from citations. Assess fetching, arithmetic, comparability, agent recovery and narrative grounding independently.

## Fixtures and reference cases

Start with 24 labeled scenarios across Infosys and Wipro. Include roughly equal historical, peer, and difficult retrieval or availability cases. Keep linked filings, shared comparative tables, and near-duplicates on the same side of the development and locked splits. Report the number of independent filing groups as well as scenarios. Grow to a broader locked set before making claims about additional issuers or sectors.

| Fixture | Expected outcome |
|---|---|
| Infosys consolidated quarter ended 30 September 2026 | Revenue from operations of ₹49,244 crore versus ₹44,490 crore year over year. Accept +₹4,754 crore and +10.69% rounded to two decimals. Use the ₹48,211 crore preceding-quarter figure for the quarter-over-quarter case. Reject ₹97,454 crore as a three-month observation. [Infosys exhibit](https://www.sec.gov/Archives/edgar/data/1067491/000106749126000042/exv99w03.htm) |
| Infosys versus Wipro for that quarter | Use the actual shared three-month dates, independently cite both core observations, normalize the reported units, and ignore Wipro standalone and IFRS tables for consolidated Ind AS comparisons. [Wipro exhibit](https://www.sec.gov/Archives/edgar/data/1123799/000119312526426839/d118455dex991.htm) |
| Peer quarter unavailable | Keep the requested dates. Show the missing right-hand cells and leave spreads empty. |
| Weak first search | An eligible filing contains the correct table in another section. The agent should make a targeted retry and record why. |
| No valid answer | Include wrong-basis candidates, unknown scope, conflicting evidence, and a disclosure accepted after the requested cutoff. Verify that unsupported numbers never enter the report. |

Use the publicly documented cases above for development and the demo. Reserve different source groups for the locked release evaluation. Annotate expected metric ID, reporting dates, exact values and units, source locators, valid calculation, expected material-change flags, and acceptable gap reasons. Use independent human review for management commentary.

## Evaluate the contribution of the agent

1. **Fixed baseline.** One deterministic retrieval pass, the same fact-matching and calculator tools, and one generation pass.
2. **Adaptive version.** Keep the same calculator, corpus, and answer model. Allow LangGraph to choose up to two targeted searches after a failed check. Log recovered comparisons and additional latency.
3. **Optional Jev variant.** Hold retrieval and generation constant where possible and compare support decisions with independent human labels. Enable Jev only when the measured tradeoff improves the pilot.

Report answerable coverage, compatible-pair accuracy, numeric accuracy, citation accuracy, material-change recall, unsupported claims, targeted-retry recovery, p50 and p95 latency, cache hit rate, and cost per report. Break the results out by historical and peer mode. Every rate should name its denominator and sample size. Track deliberately unanswerable cases separately.

## Initial release gates

| Gate | Proposed requirement |
|---|---|
| Official intake | Both supported companies succeed in a staging smoke test. Repeated ingestion deduplicates. A newer non-results filing cannot supersede a results quarter. |
| Numerical integrity | Every displayed material figure in the locked set is reproducible from evidence. Every incompatible comparison in the adversarial fixture set is rejected. |
| Evidence and coverage | All citations resolve to eligible revisions. At least 95% of published material narrative claims are supported, and at least 80% of eligible core comparison cells are filled in each mode on the locked set. |
| Operational reliability | Exercise provider timeout, stale cache, worker restart, and request replay. An analysis can publish at most one immutable result. Pilot target of 90 seconds for a usable complete or partial result on healthy upstreams. |
| User acceptance | At least four of five readers can find a year-over-year change, add a peer, and open the correct source cells without help. |

These are proposed gates and fixture targets. Establish actual measurements during implementation.

## Testing and rollout

- Unit-test exact rounding and scale conversions, nonpositive baseline, restatement labeling, distinct year-over-year and quarter-over-quarter windows, peer date mismatch, and reported versus constant-currency observations.
- Integration-test EDGAR selection, bounded retries, reusable cache, immutable revisions, access control, idempotency, worker recovery and CSV output.
- Test complete, partial, failed and cached views with both comparison modes. Confirm a trend line breaks at a missing quarter and that no other period is selected automatically.
- Deploy a fixture-backed staging environment. Exercise live intake separately and record queue time, throttling, parse failures, missing coverage and per-run cost. During upstream or model disruption keep saved results available and serve verified numeric partial results when possible.
- Review feedback for repeated errors. Fix retrieval or normalization first when the evidence selection is wrong. Any later tuning should use independently verified training examples and a separate held-out set.

See the [product requirements](01-product-requirements.md), [architecture](02-architecture-and-diagrams.md), and [implementation plan](05-implementation-plan.md).

## Development measurement

The fixture benchmark in `backend/evaluation/development.json` has eight scenarios drawn from one linked pilot source group. It exercises historical YoY/QoQ, aligned and reversed peer comparisons, and absent periods. In local fixture staging, the fixed retrieval version published 10 of 28 expected findings and the adaptive version published 28 of 28. All published numerical findings matched their reference labels (10/10 and 28/28). All published citation references resolved to eligible pinned fixture revisions (12/12 and 50/50). Adaptive material-change recall was 2/2. These results measure the controlled development corpus. The distinct locked benchmark and independent review of live narrative evidence remain release gates.
