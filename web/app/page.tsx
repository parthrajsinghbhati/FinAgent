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
type CatalogSummary = { count: number; checked_at: string | null };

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
  const fundamentalsView = view === "fundamentals";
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
  let peerReport: PeerReport | undefined;
  let peerError = false;
  let comparableReport: ComparableReport | undefined;
  let valuationError = false;
  let dcfReport: DcfReport | undefined;
  let dcfError: string | undefined;
  let fundamentalsReport: FundamentalsReport | undefined;
  let peerFundamentals: FundamentalsReport | undefined;
  let fundamentalsError = false;
  let peerFundamentalsError = false;
  let intakeStatus = "";
  let intakeMessage = "";
  let checkedAt = "";
  let selectedQuarter: Quarter | undefined;
  try {
    [companies, catalog] = await Promise.all([
      get<Issuer[]>(`/v1/issuers?q=${encodeURIComponent(query)}&limit=${query ? 50 : 12}`),
      get<CatalogSummary>("/v1/catalog"),
    ]);
    selected = companies.find((company) => company.id === issuer);
    if (!selected && typeof issuer === "string" && /^issuer_[a-z0-9_]+$/.test(issuer)) {
      selected = await get<Issuer>(`/v1/issuers/${issuer}`);
    }
    if (selected && !riskView) {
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
        const requestedPeer = peerView && peerId && peerId !== selected.id;
        peerError = peerView && !!peer && !requestedPeer;
        const [factResult, historyResult, peerResult] = await Promise.allSettled([
          get<FinancialFact[]>(`${periodPath}/facts?${parameters}`),
          request(`${periodPath}/historical?${parameters}&baseline=${mode}`, 90000).then((result) => result.json() as Promise<HistoricalReport>),
          requestedPeer
            ? request(`${periodPath}/peer?${parameters}&peer_issuer_id=${encodeURIComponent(peerId)}`, 180000).then((result) => result.json() as Promise<PeerReport>)
            : Promise.resolve(undefined),
        ]);
        if (factResult.status === "fulfilled") facts = factResult.value;
        if (historyResult.status === "fulfilled") {
          history = historyResult.value;
          facts = history.rows.map((row) => row.current);
        }
        else {
          historyError = true;
          if (factResult.status === "rejected") error = true;
        }
        if (peerResult.status === "fulfilled") peerReport = peerResult.value;
        else peerError = true;
        if (fundamentalsView) {
          const [primaryAnalysis, peerAnalysis] = await Promise.allSettled([
            request(`${periodPath}/fundamentals?${parameters}`, 90000).then(r => r.json() as Promise<FundamentalsReport>),
            peerId && peerId !== selected.id
              ? request(`/v1/issuers/${peerId}/periods/${selectedQuarter.period_end}/fundamentals?${parameters}`, 90000).then(r => r.json() as Promise<FundamentalsReport>)
              : Promise.resolve(undefined),
          ]);
          if (primaryAnalysis.status === "fulfilled") fundamentalsReport = primaryAnalysis.value;
          else fundamentalsError = true;
          if (peerAnalysis.status === "fulfilled") peerFundamentals = peerAnalysis.value;
          else peerFundamentalsError = true;
        }
        if (valuationView || dcfView) {
          try {
            const params = new URLSearchParams({ period_start: selectedQuarter.period_start });
            if (peerId && peerId !== selected.id) params.set("peer_issuer_id", peerId);
            if (priceDate) params.set("price_date", priceDate);
            if (dcfView) {
              for (const [key, value] of Object.entries(dcfOverrides)) params.set(key, value);
              const response = await fetch(`${api}${periodPath}/dcf?${params}`, { cache: "no-store", signal: AbortSignal.timeout(120000) });
              if (response.ok) dcfReport = await response.json();
              else if (response.status === 422) {
                const failure = await response.json();
                dcfError = typeof failure.detail === "string" ? failure.detail : "Check the assumption ranges and historical price date.";
              } else throw new Error("DCF unavailable");
            } else {
              comparableReport = await (await request(`${periodPath}/valuation?${params}`, 120000)).json();
            }
          } catch {
            if (dcfView) dcfError = "The DCF scenario is temporarily unavailable.";
            else valuationError = true;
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
  if (dcfReport?.price_date) datedRiskSearch.set("risk_end", dcfReport.price_date);
  if (peerId) datedRiskSearch.set("peer", peerId);

  const signedIn = clerkConfigured() && Boolean((await auth()).userId);

  return (
    <>
      <header className="border-b border-border bg-card">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-6 py-5">
          <span className="grid size-9 place-items-center rounded-lg bg-primary text-white"><ChartNoAxesCombined size={20} /></span>
          <span className="text-lg font-semibold tracking-tight">FinAgent <span className="text-primary">Delta</span></span>
          <AccountMenu />
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-14">
        <h1 className="text-3xl font-semibold tracking-tight">Companies</h1>
        <p className="mt-2 text-muted-foreground">{catalog?.checked_at ? `Search ${catalog.count} Nifty 500 constituents by company name or NSE symbol.` : "Search Indian equities by company name or NSE symbol."}</p>
        <CompanySearch key={query} initialQuery={query} initialResults={companies} />
        {error && <p role="alert" className="mt-5 rounded-lg border border-amber-300 bg-amber-50 p-4 text-amber-900">The data service is unavailable. Please try again.</p>}
        {selected && (
          <section className="mt-8 rounded-xl border border-border bg-card p-6">
            <h2 className="text-xl font-semibold">{selected.name}</h2>
            <div className="mt-2 text-sm text-muted-foreground">
              {(intakeStatus === "ok" || intakeStatus === "partial") && (facts[0]?.provider === "edgar" ? "Official SEC EDGAR results" : "Official NSE results")}
              {intakeStatus === "fixture" && "Development fixture"}
              {intakeStatus === "unsupported" && "Financial data integration for this company is pending."}
              {checkedAt && <> · Checked {new Date(checkedAt).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</>}
            </div>
            {(intakeStatus === "unavailable" || intakeStatus === "partial") && (
              <p role="status" className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                {intakeStatus === "partial" ? "Showing verified available periods. " : quarters.length ? "Showing previously verified results. " : "No verified live results available. "}{intakeMessage}
              </p>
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
            ) : <p className="mt-3 text-sm text-muted-foreground">No reporting periods indexed yet.</p>}
            {selectedQuarter && (
              <>
                <p className="mt-6 text-sm text-muted-foreground">{selectedQuarter.period_start} – {selectedQuarter.period_end} · {facts[0]?.scope === "consolidated" ? "Consolidated" : facts[0]?.scope === "standalone" ? "Standalone" : ""} {facts[0]?.basis}</p>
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

                {peerView && <PeerComparison primary={selected} selectedPeriod={selectedQuarter} query={query} report={peerReport} error={peerError} />}
                {historicalView && history && <HistoricalComparison report={history} query={query} peerId={peerId} />}
                {historicalView && historyError && <p role="status" className="mt-5 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">Historical comparison is temporarily unavailable.</p>}
                {valuationView && <ComparableValuation report={comparableReport} error={valuationError} selectedUrl={selectedUrl} query={query} selected={selected.id} periodStart={selectedQuarter.period_start} periodEnd={selectedQuarter.period_end} peerId={peerId} />}
                {dcfView && <IntrinsicValuation report={dcfReport} error={dcfError} overrides={dcfOverrides} priceDate={priceDate} query={query} issuer={selected.id} periodStart={selectedQuarter.period_start} periodEnd={selectedQuarter.period_end} peerId={peerId} peerUrl={`${selectedUrl}&view=peer`} riskUrl={`${riskPath}${datedRiskSearch.size ? `&${datedRiskSearch}` : ""}`} />}
                {fundamentalsView && <FinancialFundamentals report={fundamentalsReport} peer={peerFundamentals} error={fundamentalsError} peerError={peerFundamentalsError} />}
                {!fundamentalsView && !valuationView && !dcfView && (!peerView || peerReport) && signedIn && (
                  <AgentInvestigation
                    key={`${selected.id}:${selectedQuarter.period_start}:${selectedQuarter.period_end}:${peerView ? peerId : baseline ?? "yoy"}`}
                    primaryIssuerId={selected.id} peerIssuerId={peerView ? peerId : undefined}
                    period={selectedQuarter} baseline={baseline === "qoq" && selectedQuarter.period_type === "quarter" ? "qoq" : "yoy"}
                  />
                )}
                {!fundamentalsView && !valuationView && !dcfView && (!peerView || peerReport) && !signedIn && (
                  <section className="mt-8 border-t border-border pt-6">
                    <h3 className="text-xl font-semibold">Evidence investigation</h3>
                    <p className="mt-2 text-sm text-muted-foreground">{clerkConfigured() ? "Sign in using the account menu to run and save a private investigation." : "Configure Clerk to run and save private investigations."}</p>
                  </section>
                )}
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
              <span className={`ml-auto text-xs sm:text-sm ${company.live_data_available ? "text-primary" : "text-muted-foreground"}`}>{company.live_data_available ? "On-demand filings" : "Catalog only"}</span>
              <ArrowUpRight size={18} className="shrink-0 text-muted-foreground" />
            </Link>
          ))}
          {!companies.length && <p className="p-5 text-muted-foreground">{error ? "Catalog unavailable." : "No matching companies."}</p>}
        </section>
      </main>
    </>
  );
}
