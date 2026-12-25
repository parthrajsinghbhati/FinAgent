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


## V2 acceptance checks

- Reproduce statement data from the original Infosys and Wipro disclosures, including exact balance dates and income or cash flow durations.
- Test ratios independently with known expected outputs, zero denominators and unavailable inputs, and verify that quarter and half-year observations are never mixed.
- Match price snapshots by date and security identity; distinguish trailing and forecast multiples, exclusions and market-data gaps.
- Test discount-rate and terminal-growth boundaries, scenario monotonicity, reproducible metrics, and no unsupported investment conclusions.
- Align historical price and benchmark dates for risk calculations; disclose corporate-action handling, annualization and assumptions.
- Validate the complete pilot research flow before expanding to diverse sectors. Independent release review and market-data and regulatory permissions remain gates for public deployment.


## V2 valuation verification

The local live-mode pilot used consolidated 30 September 2026 statements and the 23 November 2026 NSE EQ close. Infosys returned P/E of 14.56×, P/B of 4.52× and proxy EV/EBITDA of 9.44×. Wipro returned 14.08×, 2.35× and 10.41× respectively. Both returned all five multiples with official source references, and the comparison returned four single-peer implied values. The unit checks cover ambiguous or wrong-series close rows, publication cutoff, filing identity, trailing-period completeness and nonpositive denominators. [NSE daily reports](https://www.nseindia.com/all-reports)


The expanded live sample also used Bajaj Finance, HDFC Bank, ICICI Lombard, Nestlé India, Reliance Industries, SBI Life and TCS. All nine companies returned three statement sections, a cited share count and at least one supported valuation multiple. Tests covered standalone insurance statements, sector-specific indicators and share totals that reconcile with a subset of the disclosed categories. The listed-trust feed returned no eligible filings for Embassy or Bagmane in this check. Listed-trust valuation still requires verified unit-level inputs, and coverage across the rest of the catalog remains to be independently verified.

The public rollout still requires market-data use and licensing review, independently reviewed evaluation, and coverage checks across additional peer groups and sectors. The pilot currently uses a 30-day historical price delay for its educational research workspace. [NSE market data policy](https://betanseapi.nseindia.com/static/market-data/nse-data-policy)


## V2 DCF verification

The live checks used the 23 November 2026 official NSE close and financials ending 30 September 2026. Infosys, Wipro and Reliance returned cited trailing cash flow, CAPM and WACC outputs, five forecasts and a sensitivity grid. Increasing Infosys's assumed cash-flow growth changed its estimate. A terminal growth rate above WACC suppressed the valuation, out-of-range assumptions returned a validation error, and the HDFC Bank example surfaced the financial-sector model gap. These checks establish scenario behavior on the sampled source data.


## V2 risk verification

The live Infosys–Wipro example used the Nifty 50 price index and the 23 November 2026 close. A 45-calendar-day request yielded 29 aligned returns and a 90-day request yielded 60. Both included source links for every close. A 100% Infosys scenario matched the Infosys series. An 80% scenario changed the portfolio return. Risk tests cover benchmark identity and date, split/bonus treatment, gaps in listed closes, missing corporate-action identity, and undefined statistics at zero variance.

The workspace uses an editable risk-free assumption, price returns excluding cash dividends, and a daily-rebalanced two-stock simulation. Validate more issuer pairs, corporate actions and trading windows before broader release. [Nifty 50 methodology and index information](https://www.niftyindices.com/indices/equity/broad-based-indices/NIFTY--50)


## Local release staging

The fixture-backed Compose stack built from the current project and applied all migrations. The automated HTTP check exercised health, readiness, request IDs, catalog search, reporting periods, published growth and spread values, source locators, anonymous report denial, and absent periods. It also rendered all six workspace views through the staging API. The historical and peer views showed fixture data. Valuation, DCF, and Risk displayed their fixture coverage gaps. Private ownership, export, and checkpoint recovery ran through the isolated backend integration suite.

The staging development benchmark rerun recovered **28/28** expected adaptive findings versus **10/28** with fixed retrieval. The adaptive variant resolved **50/50** published fact citations versus **12/12** for fixed retrieval. This used eight scenarios from one linked filing group and no hosted model calls.

## Paired verifier development results

Both hosted providers received the same nine synthetic claims in three batches per provider. Four claims were topically relevant if true but unsupported by the cited text. Both providers rejected those claims. They differed on the separate relevance label, with Groq marking all four as relevant and Jev marking them as below its default relevance threshold.

| Verifier | Support labels | Relevance labels | Correct joint accepts | False joint accepts | Median request |
|---|---:|---:|---:|---:|---:|
| Groq gpt-oss-20b | 9/9 | 9/9 | 3/3 | 0 | 0.895 s |
| Jev 1.16.0 at 0.85 | 9/9 | 5/9 | 3/3 | 0 | 0.425 s |

These timings are for three local requests to each hosted verifier. Actual billed cost was unavailable. This is a paired experiment with Groq as a verifier. FinAgent's regular Groq path without Jev uses attributed excerpts. The development result does not establish a release default for live narrative claims.

## Locked evaluation handoff

The [24-case review packet](07-benchmark-review.md) groups the candidate questions and provides links to the starting official filings. Independent labels and the frozen source snapshot are pending.

Prepare at least 24 cases with `split` set to `locked` and record the independent reviewer outside the development benchmark. Use the existing development manifest as the field reference. Give each case a distinct ID, filing group and any linked source groups. Include the complete pinned SHA-256 set, canonical metric labels, exact expected values or gap reasons, and material-change labels where appropriate. The runner rejects overlapping development groups and stops if the selected revisions differ from the annotated hashes.

Independent narrative review, wider issuer validation, and public market-data clearance remain open for a live-data production release.


## Expanded live coverage review

A fresh live-mode database synchronized all 500 Nifty constituents. Twelve additional issuers were evaluated for the quarter ended 30 September 2026 using the 23 November 2026 NSE closing session. All twelve yielded three cited statement sections, a reconciled market capitalization and at least one supported valuation multiple. This expands the documented statement and valuation sample to 21 issuers.

- Larsen & Toubro, Bharti Airtel, Tata Power, Dr. Reddy's Laboratories, Asian Paints, Maruti Suzuki, Sun Pharma, DLF and Adani Ports each returned five multiples.
- ICICI Bank and SBI returned two equity multiples each. HDFC Life returned P/B. The HDFC Life filings did not provide a compatible trailing owner-attributable earnings figure for P/E.
- Eight issuers returned a five-year DCF scenario. Tata Power's trailing cash-flow proxy was nonpositive. The two banks and insurer require a sector-appropriate model.
- The SBI–ICICI Bank portfolio had 29 common daily returns in the requested 45-day window. Each used close had an archive citation, and a 100% SBI allocation reproduced the SBI series.
- Wipro's official 1-for-1 bonus on 3 December 2024 changed its mechanically unadjusted close-to-close move from −50.11% to −0.21% after adjustment. [2 December NSE archive](https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20241202_F_0000.csv.zip) · [3 December NSE archive](https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20241203_F_0000.csv.zip)

The runner validates evidence metadata, publication cutoffs, and consistency of published values. Independent review of normalized figures against the original filings is still required for the locked benchmark.

## Hosted portfolio verification

The [public fixture workspace](https://fin-agent-kappa.vercel.app/) runs on Vercel Hobby, Render Free and Neon Free. The hosted worker deployed from GitHub and processed a signed-in Infosys investigation. Groq returned HTTP 200. The report reopened from My reports with two verified facts and a partial outcome because no explanatory passage could be verified for the chosen period. This fixture run does not exercise Jev’s narrative judgment.

The hosted startup was also exercised locally in live mode on a fresh database. It synchronized 500 NSE constituents and retrieved five Wipro reporting periods through the API, with an `ok` intake status. A separate one-request Jev check returned valid typed scores for three synthetic claims. Two joint support-and-relevance judgments matched the expected labels. This confirms the integration and leaves independent accuracy evaluation open.

The portfolio deployment uses a Clerk development instance. A production Clerk instance requires a domain the operator owns. The fixture release keeps public market-data use outside the deployed workflow until the relevant usage terms are confirmed. [Clerk deployment requirements](https://clerk.com/docs/guides/development/deployment/vercel) · [NSE data-use policy](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/NSE_Data_Sharing%26Usage_Policy.pdf)
