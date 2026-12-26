import Link from "next/link";
import { Suspense, type ComponentProps } from "react";
import { auth } from "@clerk/nextjs/server";
import { clerkConfigured } from "@/lib/clerk-config";
import { ArrowUpRight, Building2, ChartNoAxesCombined } from "lucide-react";
import { CompanySearch, type Issuer } from "@/components/company-search";
import { HistoricalComparison } from "@/components/historical-comparison";
import { PeerComparison } from "@/components/peer-comparison";
import { AccountMenu } from "@/components/account-menu";
import { ComparableValuation, type ComparableReport } from "@/components/comparable-valuation";
import { RiskPortfolio, type RiskInputs, type RiskReport } from "@/components/risk-portfolio";
import { IntrinsicValuation, dcfFields, type DcfOverrides, type DcfReport } from "@/components/intrinsic-valuation";
import { FinancialFundamentals, type FundamentalsReport } from "@/components/financial-fundamentals";
import { AgentInvestigation } from "@/components/agent-investigation";
import { type FinancialFact, type HistoricalReport, type PeerReport, formatValue, gapLabel, metricLabel } from "@/lib/financial-history";

export const dynamic = "force-dynamic";

type Quarter = { period_start: string; period_end: string; source_mode: string; period_type: string };
type CatalogSummary = { count: number; checked_at: string | null; data_mode: "fixture" | "live" };

const api = process.env.FINAGENT_API_URL ?? "http://127.0.0.1:8000";

const apiReadTimeout = api.startsWith("https://") ? 90_000 : 5_000;

async function request(path: string, timeout = apiReadTimeout) {
  const response = await fetch(`${api}${path}`, { cache: "no-store", signal: AbortSignal.timeout(timeout) });
  if (!response.ok) throw new Error("API unavailable");
  return response;
}

async function get<T>(path: string): Promise<T> {
  return (await request(path)).json();
}

async function PeerWorkspace({ path, ...props }: ComponentProps<typeof PeerComparison> & { path: string }) {
  try {
    const report = await (await request(path, 180_000)).json() as PeerReport;
    return <PeerComparison {...props} report={report} />;
  } catch {
    return <PeerComparison {...props} error />;
  }
}

async function FinancialsWorkspace({ path, peerPath }: { path: string; peerPath?: string }) {
  const [primary, peer] = await Promise.allSettled([
    get<FundamentalsReport>(path),
    peerPath ? get<FundamentalsReport>(peerPath) : Promise.resolve(undefined),
  ]);
  return <FinancialFundamentals report={primary.status === "fulfilled" ? primary.value : undefined}
    peer={peer.status === "fulfilled" ? peer.value : undefined}
    error={primary.status === "rejected"} peerError={peer.status === "rejected"} />;
}

async function DcfWorkspace({ path, riskEndUrl, ...props }: Omit<ComponentProps<typeof IntrinsicValuation>, "report" | "error"> & {
  path: string;
  riskEndUrl: URLSearchParams;
}) {
  let report: DcfReport | undefined;
  let error: string | undefined;
  try {
    const response = await fetch(`${api}${path}`, { cache: "no-store", signal: AbortSignal.timeout(120_000) });
    if (response.ok) report = await response.json();
    else if (response.status === 422) {
      const failure = await response.json();
      error = typeof failure.detail === "string" ? failure.detail : "Check the assumption ranges and historical price date.";
    } else throw new Error("DCF unavailable");
  } catch {
    error = "The DCF scenario is temporarily unavailable.";
  }
  const riskQuery = new URLSearchParams(riskEndUrl);
  if (report?.price_date) riskQuery.set("risk_end", report.price_date);
  return <IntrinsicValuation {...props} report={report} error={error} riskUrl={`${props.riskUrl}${riskQuery.size ? `&${riskQuery}` : ""}`} />;
}

async function RiskWorkspace({ parameters, ...props }: Omit<ComponentProps<typeof RiskPortfolio>, "report" | "error"> & {
  parameters: URLSearchParams;
}) {
  let report: RiskReport | undefined;
  let error: string | undefined;
  try {
    const response = await fetch(`${api}/v1/issuers/${props.issuer.id}/risk?${parameters}`, { cache: "no-store", signal: AbortSignal.timeout(240000) });
    if (response.ok) report = await response.json();
    else if (response.status === 422) {
      const failure = await response.json();
      error = typeof failure.detail === "string" ? failure.detail : "Check the date, window, and scenario inputs.";
    } else throw new Error("Market risk unavailable");
  } catch {
    error = "The market risk report is temporarily unavailable.";
  }
  return <RiskPortfolio {...props} report={report} error={error} />;
}

export default async function Home({ searchParams }: { searchParams: Promise<{ q?: string | string[]; issuer?: string | string[]; quarter?: string | string[]; start?: string | string[]; baseline?: string | string[]; view?: string | string[]; peer?: string | string[]; price_date?: string | string[] } & Partial<Record<keyof DcfOverrides | keyof RiskInputs, string | string[]>>> }) {
  const { q = "", issuer, quarter, start, baseline, view, peer, price_date, risk_end, risk_days, risk_weight, risk_rate, ...assumptions } = await searchParams;
  const dcfOverrides: DcfOverrides = {};
  for (const { key } of dcfFields) {
    const entry = assumptions[key];
    if (typeof entry === "string" && entry.length <= 16 && entry !== "") dcfOverrides[key] = entry;
  }
  const peerView = view === "peer";
  const fundamentalsView = view === "fundamentals" || !view;
  const valuationView = view === "valuation";
  const dcfView = view === "dcf";
  const riskView = view === "risk";
  const historicalView = !peerView && !fundamentalsView && !valuationView && !dcfView && !riskView;
  const dcfQuery = new URLSearchParams(dcfOverrides).toString();
  const dcfLinkParams = dcfQuery ? `&${dcfQuery}` : "";
  const priceDate = typeof price_date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(price_date) ? price_date : undefined;
  const peerId = typeof peer === "string" && /^issuer_[a-z0-9_]+$/.test(peer) ? peer : undefined;
  const parameters = new URLSearchParams();
  const riskInputs: RiskInputs = {};
  const riskFields = [["risk_end", risk_end, "end"], ["risk_days", risk_days, "days"],
    ["risk_weight", risk_weight, "weight"], ["risk_rate", risk_rate, "rate"]] as const;
  for (const [key, value, apiName] of riskFields) {
    if (typeof value !== "string" || !value || value.length > 16) continue;
    parameters.set(apiName, value);
    riskInputs[key] = value;
  }
  if (peerId) parameters.set("peer_issuer_id", peerId);
  const query = (typeof q === "string" ? q : q[0] ?? "").slice(0, 100);
  let companies: Issuer[] = [];
  let quarters: Quarter[] = [];
  let selected: Issuer | undefined;
  let error = false;
  let catalog: CatalogSummary | undefined;
  let facts: FinancialFact[] = [];
  let history: HistoricalReport | undefined;
  let historyError = false;
  let comparableReport: ComparableReport | undefined;
  let valuationError = false;
  let intakeStatus = "";
  let intakeMessage = "";
  let checkedAt = "";
  let selectedQuarter: Quarter | undefined;
  try {
    const selectedIssuer = typeof issuer === "string" && /^issuer_[a-z0-9_]+$/.test(issuer)
      ? get<Issuer>(`/v1/issuers/${issuer}`).catch(() => undefined) : Promise.resolve(undefined);
    [companies, catalog, selected] = await Promise.all([
      get<Issuer[]>(`/v1/issuers?q=${encodeURIComponent(query)}&limit=${query ? 50 : 12}`),
      get<CatalogSummary>("/v1/catalog"),
      selectedIssuer,
    ]);
    selected ??= companies.find((company) => company.id === issuer);
    if (selected) {
      const response = await request(`/v1/issuers/${selected.id}/periods`, 90000);
      quarters = await response.json();
      intakeStatus = response.headers.get("x-intake-status") ?? "";
      intakeMessage = response.headers.get("x-intake-message") ?? "";
      checkedAt = response.headers.get("x-intake-checked-at") ?? "";
      selectedQuarter = quarter
        ? quarters.find((item) => item.period_end === quarter && (!start || item.period_start === start))
        : quarters[0];
      if (selectedQuarter) {
        const periodPath = `/v1/issuers/${selected.id}/periods/${selectedQuarter.period_end}`;
        const parameters = `period_start=${selectedQuarter.period_start}`;
        const mode = baseline === "qoq" && selectedQuarter.period_type === "quarter" ? "qoq" : "yoy";
        if (historicalView) {
          try {
            const historical = await (await request(`${periodPath}/historical?${parameters}&baseline=${mode}`, 90_000)).json() as HistoricalReport;
            history = historical;
            facts = historical.rows.map((row) => row.current);
          } catch {
            historyError = true;
            facts = await get<FinancialFact[]>(`${periodPath}/facts?${parameters}`);
          }
        }
        if (valuationView) {
          try {
            const params = new URLSearchParams({ period_start: selectedQuarter.period_start });
            if (peerId && peerId !== selected.id) params.set("peer_issuer_id", peerId);
            if (priceDate) params.set("price_date", priceDate);
            comparableReport = await (await request(`${periodPath}/valuation?${params}`, 120_000)).json();
          } catch {
            valuationError = true;
          }
        }
      }
    }
  } catch {
    error = true;
  }

  const rootUrl = selected ? `?q=${encodeURIComponent(query)}&issuer=${selected.id}` : "";
  const periodEnd = selectedQuarter?.period_end ?? (typeof quarter === "string" && /^\d{4}-\d{2}-\d{2}$/.test(quarter) ? quarter : undefined);
  const periodStart = selectedQuarter?.period_start ?? (typeof start === "string" && /^\d{4}-\d{2}-\d{2}$/.test(start) ? start : undefined);
  const periodUrl = `${rootUrl}${periodEnd ? `&quarter=${periodEnd}` : ""}${periodStart ? `&start=${periodStart}` : ""}`;
  const selectedUrl = `${periodUrl}&baseline=${baseline === "qoq" && selectedQuarter?.period_type === "quarter" ? "qoq" : "yoy"}${peerId ? `&peer=${encodeURIComponent(peerId)}` : ""}${priceDate ? `&price_date=${priceDate}` : ""}`;
  const riskSearch = new URLSearchParams(riskInputs);
  const riskPath = `${periodUrl}&view=risk`;
  const riskUrl = `${riskPath}${riskSearch.size ? `&${riskSearch}` : ""}`;
  const datedRiskSearch = new URLSearchParams(riskSearch);
  if (peerId) datedRiskSearch.set("peer", peerId);
  const selectedPath = `/v1/issuers/${selected?.id}/periods/${selectedQuarter?.period_end}`;
  const selectedPeer = selected && peerId !== selected.id ? peerId : undefined;
  const comparisonParams = new URLSearchParams(selectedQuarter ? { period_start: selectedQuarter.period_start } : {});
  if (selectedPeer) comparisonParams.set("peer_issuer_id", selectedPeer);
  const dcfParams = new URLSearchParams(comparisonParams);
  if (priceDate) dcfParams.set("price_date", priceDate);
  for (const [key, value] of Object.entries(dcfOverrides)) dcfParams.set(key, value);

  const signedIn = clerkConfigured() && Boolean((await auth()).userId);

  return (
    <>
      <header className="border-b border-border bg-card">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-6 py-5">
          <Link href="/" aria-label="FinAgent Delta home" className="inline-flex items-center gap-3 rounded-lg focus-visible:outline-2 focus-visible:outline-primary">
            <span className="grid size-9 place-items-center rounded-lg bg-primary text-white"><ChartNoAxesCombined size={20} aria-hidden="true" /></span>
            <span className="text-lg font-semibold tracking-tight">FinAgent <span className="text-primary">Delta</span></span>
          </Link>
          <AccountMenu />
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-14">
        <h1 className="text-3xl font-semibold tracking-tight">Companies</h1>
        <p className="mt-2 text-muted-foreground">{catalog?.checked_at ? `Search ${catalog.count} NSE companies by name or symbol.` : "Search Indian equities by company name or NSE symbol."}</p>
        {catalog?.data_mode === "fixture" && <p className="mt-1 text-sm text-muted-foreground">For real company figures, <Link href="/annual" className="font-medium text-primary hover:underline">browse open annual statements</Link>. The investigation workspace uses sample filings.</p>}
        <Link href="/calculators" className="mt-2 inline-block text-sm font-medium text-primary hover:underline">Open DCF and Risk calculators</Link>
        <CompanySearch key={query} initialQuery={query} initialResults={companies} />
        {error && <p role="alert" className="mt-5 rounded-lg border border-amber-300 bg-amber-50 p-4 text-amber-900">The data service is unavailable. Please try again.</p>}
        {selected && (
          <section className="mt-8 rounded-xl border border-border bg-card p-6">
            <h2 className="text-xl font-semibold">{selected.name}</h2>
            {catalog?.data_mode === "fixture" && <Link href={`/annual?symbol=${encodeURIComponent(selected.nse_symbol)}`} className="mt-2 inline-block text-sm font-medium text-primary hover:underline">Open annual statements for {selected.nse_symbol}</Link>}
            <div className="mt-2 text-sm text-muted-foreground">
              {(intakeStatus === "ok" || intakeStatus === "partial") && "Official filing results"}
              {intakeStatus === "fixture" && "Development fixture"}
              {intakeStatus === "unsupported" && "Financial data integration for this company is pending."}
              {checkedAt && <> · Checked {new Date(checkedAt).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</>}
            </div>
            {(intakeStatus === "unavailable" || intakeStatus === "partial") && (
              <p role="status" className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                {intakeStatus === "partial" ? "Showing verified available periods. " : quarters.length ? "Showing previously verified results. " : "No verified live results available. "}{intakeMessage}
              </p>
            )}
            {signedIn && (selectedQuarter || (!quarter && catalog?.data_mode === "live" && selected.live_data_available)) ? (
              <AgentInvestigation
                key={`${selected.id}:${selectedQuarter?.period_start}:${selectedQuarter?.period_end}:${peerView ? selectedPeer : baseline ?? "yoy"}`}
                primaryIssuerId={selected.id} peerIssuerId={peerView ? selectedPeer : undefined}
                period={selectedQuarter} baseline={baseline === "qoq" && selectedQuarter?.period_type === "quarter" ? "qoq" : "yoy"}
              />
            ) : (
              <section className="mt-6 border-t border-border pt-5" aria-labelledby="ask-company-heading">
                <h3 id="ask-company-heading" className="text-lg font-semibold">Ask FinAgent</h3>
                <p className="mt-1 text-sm text-muted-foreground">{!selectedQuarter && (catalog?.data_mode !== "live" || !selected.live_data_available || quarter)
                  ? "Choose an indexed reporting period to ask a question about this company."
                  : clerkConfigured() ? "Sign in to ask a question and save the cited report." : "Configure Clerk to ask a question and save the cited report."}</p>
              </section>
            )}
            <nav aria-label="Company analysis" className="mt-7 flex flex-wrap gap-2 border-b border-border">
              <Link prefetch={false} href={`${selectedUrl}&view=historical`} aria-current={historicalView ? "page" : undefined}
                className={`border-b-2 px-4 py-3 text-sm font-semibold ${historicalView ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`}>Historical</Link>
              <Link prefetch={false} href={`${selectedUrl}&view=peer`} aria-current={peerView ? "page" : undefined}
                className={`border-b-2 px-4 py-3 text-sm font-semibold ${peerView ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`}>Peer</Link>
              <Link prefetch={false} href={`${selectedUrl}&view=fundamentals`} aria-current={fundamentalsView ? "page" : undefined}
                className={`border-b-2 px-4 py-3 text-sm font-semibold ${fundamentalsView ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`}>Financials</Link>
              <Link prefetch={false} href={`${selectedUrl}&view=valuation`} aria-current={valuationView ? "page" : undefined}
                className={`border-b-2 px-4 py-3 text-sm font-semibold ${valuationView ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`}>Valuation</Link>
              <Link prefetch={false} href={`${selectedUrl}&view=dcf${dcfLinkParams}`} aria-current={dcfView ? "page" : undefined}
                className={`border-b-2 px-4 py-3 text-sm font-semibold ${dcfView ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`}>DCF</Link>
              <Link prefetch={false} href={`${riskUrl}${peerId ? `&peer=${encodeURIComponent(peerId)}` : ""}`} aria-current={riskView ? "page" : undefined}
                className={`border-b-2 px-4 py-3 text-sm font-semibold ${riskView ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`}>Risk</Link>
            </nav>
            {catalog?.data_mode === "fixture" && (riskView || dcfView) && <Link
              href={`/calculators?symbol=${encodeURIComponent(selected.nse_symbol)}&view=${riskView ? "risk" : "dcf"}`}
              className="mt-4 inline-block text-sm font-medium text-primary hover:underline">
              {riskView ? "Calculate risk from your CSV" : "Run a DCF with annual figures and your assumptions"}
            </Link>}
            {riskView && (
              <Suspense key={`${riskUrl}&peer=${peerId ?? ""}`} fallback={<p role="status" className="mt-6 text-sm text-muted-foreground">Loading historical stock and index archives. The first request for a window may take longer.</p>}>
                <RiskWorkspace parameters={parameters} issuer={selected} query={query} peerId={peerId}
                  baseUrl={riskUrl} inputs={riskInputs} period={periodEnd} periodStart={periodStart} />
              </Suspense>
            )}
            {!riskView && <>
            <h3 className="mt-6 text-sm font-medium text-muted-foreground">Indexed reporting periods</h3>
            {quarters.length ? (
              <div className="mt-3 flex flex-wrap gap-2">
                {quarters.map((item) => (
                  <Link prefetch={false} key={`${item.period_start}-${item.period_end}`}
                    href={`?q=${encodeURIComponent(query)}&issuer=${selected.id}&quarter=${item.period_end}&start=${item.period_start}&baseline=${baseline === "qoq" && item.period_type === "quarter" ? "qoq" : "yoy"}&view=${dcfView ? "dcf" : valuationView ? "valuation" : fundamentalsView ? "fundamentals" : peerView ? "peer" : "historical"}${peerId ? `&peer=${encodeURIComponent(peerId)}` : ""}${priceDate ? `&price_date=${priceDate}` : ""}${dcfView ? dcfLinkParams : ""}`}
                    className={`rounded-lg border px-3 py-2 text-sm ${selectedQuarter?.period_end === item.period_end && selectedQuarter.period_start === item.period_start ? "border-primary bg-primary text-white" : "border-border hover:bg-muted"}`}>
                    {item.period_type === "half_year" ? "Half-year · " : item.period_type === "annual" ? "Annual · " : ""}{item.period_end}
                  </Link>
                ))}
              </div>
            ) : <p className="mt-3 text-sm text-muted-foreground">{intakeStatus === "fixture" ? "This company has no filings in the sample dataset." : "No verified reporting periods are available for this company yet."}</p>}
            {!!quarters.length && !selectedQuarter && <p role="status" className="mt-3 text-sm text-muted-foreground">The requested reporting period is unavailable. Choose an indexed period above.</p>}
            {selectedQuarter && (
              <>
                {historicalView && <><p className="mt-6 text-sm text-muted-foreground">{selectedQuarter.period_start} – {selectedQuarter.period_end} · {facts[0]?.scope === "consolidated" ? "Consolidated" : facts[0]?.scope === "standalone" ? "Standalone" : ""} {facts[0]?.basis}</p>
                <div className="mt-3 grid gap-3 sm:grid-cols-3">
                  {facts.map((fact) => {
                    const currentIssue = history?.rows.find((row) => row.metric === fact.metric)?.current_gap_reason;
                    return <div key={fact.id} className="rounded-lg border border-border p-4">
                      <p className="text-sm text-muted-foreground">{metricLabel(fact.metric)}</p>
                      <p className="mt-2 text-2xl font-semibold tracking-tight">{currentIssue ? "—" : formatValue(fact)}</p>
                      {currentIssue && <p className="mt-2 text-xs text-amber-800">{gapLabel(currentIssue)}</p>}
                      {fact.source_mode === "live" && <a href={fact.official_url} target="_blank" rel="noreferrer" className="mt-3 inline-flex items-center gap-1 text-sm text-primary hover:underline">{fact.provider === "nse" ? "NSE filing" : "SEC filing"} <ArrowUpRight size={13} /></a>}
                    </div>;
                  })}
                </div>
                {!facts.some((fact) => fact.metric === "operating_margin") && <p className="mt-4 text-sm text-muted-foreground">Operating margin unavailable in the eligible statement.</p>}
                </>}

                {peerView && (selectedPeer ? (
                  <Suspense key={`${selectedPath}?${comparisonParams}`} fallback={<PeerComparison primary={selected} selectedPeriod={selectedQuarter} query={query} error={false} loading />}>
                    <PeerWorkspace path={`${selectedPath}/peer?${comparisonParams}`} primary={selected} selectedPeriod={selectedQuarter} query={query} error={false} />
                  </Suspense>
                ) : <PeerComparison primary={selected} selectedPeriod={selectedQuarter} query={query} error={!!peer} />)}
                {historicalView && history && <HistoricalComparison report={history} query={query} peerId={peerId} />}
                {historicalView && historyError && <p role="status" className="mt-5 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">Historical comparison is temporarily unavailable.</p>}
                {valuationView && <ComparableValuation report={comparableReport} error={valuationError} selectedUrl={selectedUrl} query={query} selected={selected.id} periodStart={selectedQuarter.period_start} periodEnd={selectedQuarter.period_end} peerId={peerId} />}
                {dcfView && <Suspense key={`${selectedPath}?${dcfParams}`} fallback={<p role="status" className="mt-6 text-sm text-muted-foreground">Loading the cash-flow and closing-price inputs for this DCF.</p>}>
                  <DcfWorkspace path={`${selectedPath}/dcf?${dcfParams}`} overrides={dcfOverrides} priceDate={priceDate} query={query} issuer={selected.id} periodStart={selectedQuarter.period_start} periodEnd={selectedQuarter.period_end} peerId={selectedPeer} peerUrl={`${selectedUrl}&view=peer`} riskUrl={riskPath} riskEndUrl={datedRiskSearch} />
                </Suspense>}
                {fundamentalsView && <Suspense key={`${selectedPath}?${comparisonParams}`} fallback={<p role="status" className="mt-6 text-sm text-muted-foreground">Loading income, balance-sheet and cash-flow statements.</p>}>
                  <FinancialsWorkspace path={`${selectedPath}/fundamentals?period_start=${selectedQuarter.period_start}`} peerPath={selectedPeer ? `/v1/issuers/${selectedPeer}/periods/${selectedQuarter.period_end}/fundamentals?period_start=${selectedQuarter.period_start}` : undefined} />
                </Suspense>}
              </>
            )}
            </>}
          </section>
        )}
        <section className="mt-8 overflow-hidden rounded-xl border border-border bg-card" aria-label="Company catalog">
          <div className="border-b border-border px-5 py-4 text-sm font-medium text-muted-foreground">{query ? "Search results" : "Featured companies"}</div>
          {companies.map((company) => (
            <Link prefetch={false} key={company.id} href={`?q=${encodeURIComponent(company.nse_symbol)}&issuer=${encodeURIComponent(company.id)}`} className="flex items-center gap-4 border-b border-border px-5 py-5 last:border-b-0 hover:bg-muted">
              <span className="grid size-10 place-items-center rounded-lg bg-muted text-primary"><Building2 size={19} /></span>
              <span><span className="block font-semibold">{company.name}</span><span className="text-sm text-muted-foreground">NSE · {company.nse_symbol}{company.industry ? ` · ${company.industry}` : ""}</span></span>
              <span className={`ml-auto text-xs sm:text-sm ${company.live_data_available ? "text-primary" : "text-muted-foreground"}`}>{catalog?.data_mode === "fixture" ? "Sample catalog" : company.live_data_available ? "On-demand filings" : "Catalog only"}</span>
              <ArrowUpRight size={18} className="shrink-0 text-muted-foreground" />
            </Link>
          ))}
          {!companies.length && <p className="p-5 text-muted-foreground">{error ? "Catalog unavailable." : "No matching companies."}</p>}
        </section>
      </main>
    </>
  );
}
