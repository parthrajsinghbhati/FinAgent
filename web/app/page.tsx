import Link from "next/link";
import { Suspense } from "react";
import { Building2, ChartNoAxesCombined } from "lucide-react";
import { Show, SignInButton } from "@clerk/nextjs";
import { AgentInvestigation } from "@/components/agent-investigation";
import { clerkConfigured } from "@/lib/clerk-config";
import { AccountMenu } from "@/components/account-menu";
import { RiskChart } from "@/components/risk-chart";
import { UsCompanySearch } from "@/components/us-company-search";
import { UsDcf } from "@/components/us-dcf";
import { calculateRisk } from "@/lib/research-calculators";
import { financialRatios, statementFields, type Field, type FilingPeriod } from "@/lib/sec-financials";
import { companyByTicker, searchCompanies, usIssuerId, type UsCompany } from "@/lib/us-catalog";
import { getFinancials, getMarketPrices } from "@/lib/us-data";
import { benchmarkTicker, marketLicense, marketSource } from "@/lib/us-market";

const views = [["financials", "Financials"], ["peer", "Peer comparison"], ["dcf", "DCF"], ["risk", "Risk"]] as const;
type Params = Record<string, string | string[] | undefined>;
const text = (value: Params[string]) => typeof value === "string" ? value.trim().slice(0, 100) : "";
const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const display = (field: Field, value?: number) => value === undefined ? "—" : field === "shares"
  ? `${number.format(value / 1e6)}M` : field === "dilutedEps" ? currency.format(value) : number.format(value / 1e6);
const companyUrl = (symbol: string, view = "financials") => `/?${new URLSearchParams({ symbol, view })}`;

function FilingLink({ period }: { period: FilingPeriod }) {
  return <a href={period.source} className="text-primary hover:underline">{period.kind === "Annual" ? "10-K" : "10-Q"} · {period.end}</a>;
}

function Statements({ periods, company, period }: { periods: FilingPeriod[]; company: UsCompany; period: FilingPeriod }) {
  return <section className="space-y-5">
    <form action="/" className="flex flex-wrap items-center gap-2">
      <input type="hidden" name="symbol" value={company.ticker} />
      <label htmlFor="reporting-period" className="text-sm font-medium">Reporting period</label>
      <select name="period" id="reporting-period" defaultValue={period.end} className="rounded-md border border-border bg-background px-3 py-1.5 text-sm">
        {periods.map(item => <option key={item.end} value={item.end}>{item.kind} · {item.end}</option>)}
      </select>
      <button className="rounded-md border border-border px-3 py-1.5 text-sm font-medium">View period</button>
    </form>
    <p className="text-sm text-muted-foreground"><FilingLink period={period} /> · Filed {period.filed} · USD millions unless stated</p>
    <section>
      <h2 className="mb-2 text-lg font-semibold">Financial ratios</h2>
      <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
        {financialRatios(period).map(({ label, value, unit, formula }) => <div key={label} className="rounded-lg border border-border bg-muted p-3">
          <dt className="text-sm font-medium">{label}</dt><dd className="text-xl font-semibold">{value === undefined ? "—" : `${number.format(value)}${unit}`}</dd>
          <dd className="text-xs text-muted-foreground">{formula}</dd>
        </div>)}
      </dl>
    </section>
    <div className="grid gap-4 lg:grid-cols-3">
      {Object.entries(statementFields).map(([section, fields]) => <section key={section} className="rounded-lg border border-border">
        <h2 className="bg-muted px-3 py-2 font-semibold">{section}</h2>
        {section === "Cash-flow statement" && period.cashFlowStart && <p className="px-3 pt-2 text-xs text-muted-foreground">
          {period.kind === "Quarterly" ? "Fiscal year to date" : "Fiscal year"} · {period.cashFlowStart} to {period.end}
        </p>}
        <dl className="divide-y divide-border px-3 text-sm">
          {Object.entries(fields).map(([field, label]) => <div key={field} className="flex justify-between gap-2 py-2">
            <dt>{label}{field === "shares" && period.sharesDate && period.sharesDate !== period.end ? ` (${period.sharesDate})` : ""}</dt>
            <dd className="shrink-0 tabular-nums">{display(field as Field, period.values[field as Field])}</dd>
          </div>)}
        </dl>
      </section>)}
    </div>
    <p className="text-xs text-muted-foreground">Selected USD facts from standardized SEC tags. A dash means the matching figure is unavailable.</p>
  </section>;
}

async function FinancialWorkspace({ company, date, dcf }: { company: UsCompany; date: string; dcf?: boolean }) {
  try {
    const report = await getFinancials(company.cik);
    const { periods } = report;
    if (!periods.length) return <p role="status">No eligible USD financial statement was found in SEC 10-K or 10-Q filings for {company.ticker}.</p>;
    if (!dcf) return <Statements company={company} periods={periods} period={periods.find(item => item.end === date) ?? periods[0]} />;
    const annual = periods.find(item => item.kind === "Annual");
    if (!annual) return <p role="status">An annual SEC filing is needed to build the DCF.</p>;
    if (report.financialSector) return <p role="status">This issuer needs a sector-specific valuation model. Its SEC statements and available ratios are in Financials.</p>;
    const { operatingCash, capex, shares } = annual.values;
    if (operatingCash === undefined || capex === undefined || capex < 0) return <p role="status">The latest annual filing lacks the matching operating cash flow or capital expenditure required for this model. <FilingLink period={annual} /></p>;
    const base = operatingCash - capex;
    if (base <= 0) return <p role="status">Annual operating cash flow less capital spending was {currency.format(base / 1e6)} million. This growth model requires positive starting cash flow. <FilingLink period={annual} /></p>;
    return <UsDcf base={base} shares={shares && shares > 0 ? shares : undefined} source={annual.source} end={annual.end} />;
  } catch (error) {
    console.error("Financials request failed", company.ticker, error);
    return <p role="status">SEC financial statements are temporarily unavailable. Try again in a few minutes.</p>;
  }
}

async function PeerWorkspace({ company, peer }: { company: UsCompany; peer?: UsCompany }) {
  if (!peer) return null;
  try {
    const [left, right] = await Promise.all([getFinancials(company.cik), getFinancials(peer.cik)]);
    const a = left.periods.find(item => item.kind === "Annual");
    const b = a && right.periods.find(item => item.kind === "Annual" &&
      Math.abs(Date.parse(item.end) - Date.parse(a.end)) <= 100 * 86_400_000);
    if (!a || !b) return <p role="status">These companies have no comparable annual SEC periods within 100 days of each other.</p>;
    return <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full min-w-max text-right text-sm">
        <caption className="px-3 py-2 text-left font-medium">Annual financial comparison · USD millions unless stated</caption>
        <thead className="bg-muted"><tr><th className="p-3 text-left" scope="col">Measure</th>
          <th className="p-3" scope="col">{company.ticker}<br /><FilingLink period={a} /></th>
          <th className="p-3" scope="col">{peer.ticker}<br /><FilingLink period={b} /></th>
        </tr></thead>
        <tbody>{(["revenue", "operatingIncome", "netIncome", "operatingCash", "capex"] as const).map(field =>
          <tr key={field} className="border-t border-border">
            <th className="p-3 text-left font-medium" scope="row">{Object.assign({}, ...Object.values(statementFields))[field]}</th>
            <td className="p-3 tabular-nums">{display(field, a.values[field])}</td>
            <td className="p-3 tabular-nums">{display(field, b.values[field])}</td>
          </tr>)}
          {financialRatios(a).map(({ label, value, unit }, index) => {
            const other = financialRatios(b)[index].value;
            return <tr key={label} className="border-t border-border"><th scope="row" className="p-3 text-left font-medium">{label}</th>
              <td className="p-3">{value === undefined ? "—" : `${number.format(value)}${unit}`}</td>
              <td className="p-3">{other === undefined ? "—" : `${number.format(other)}${unit}`}</td></tr>;
          })}
        </tbody>
      </table>
    </div>;
  } catch (error) {
    console.error("SEC peer request failed", company.ticker, peer.ticker, error);
    return <p role="status">The SEC comparison is temporarily unavailable.</p>;
  }
}

function MarketAttribution() {
  return <p className="text-xs text-muted-foreground">Price data by <a href={marketSource} className="text-primary hover:underline">post-no-preference on DoltHub</a> under <a href={marketLicense} className="text-primary hover:underline">CC BY-SA 4.0</a>. FinAgent adjusts closes for splits and calculates the displayed results, shared under the same license. Returns exclude dividends.</p>;
}

async function RiskWorkspace({ company }: { company: UsCompany }) {
  const date = new Date();
  const today = date.toISOString().slice(0, 10);
  date.setUTCDate(date.getUTCDate() - 365);
  const since = date.toISOString().slice(0, 10);
  try {
    const [stock, benchmark] = await Promise.allSettled([
      getMarketPrices(company.ticker, since), getMarketPrices(benchmarkTicker, since),
    ]);
    if (stock.status === "rejected") throw stock.reason;
    const points = stock.value.filter(point => point.date <= today);
    if (points.length < 21) return <><p role="status">The price feed has fewer than 21 daily closes for {company.ticker} in the last year.</p><MarketAttribution /></>;
    const proxy = benchmark.status === "fulfilled" ? benchmark.value.filter(point => point.date <= today) : undefined;
    const risk = calculateRisk(points, proxy);
    const benchmarkByDate = new Map(proxy?.map(point => [point.date, point.price]));
    const normalizedStart = benchmarkByDate.get(risk.start);
    const chart = risk.path.map(point => {
      const price = benchmarkByDate.get(point.date);
      return { ...point, benchmark: normalizedStart && price ? price / normalizedStart * 100 : undefined };
    });
    return <section className="space-y-4">
      <div><h2 className="text-xl font-semibold">Historical stock risk</h2>
        <p className="text-sm text-muted-foreground">{risk.start} to {risk.end} · {risk.returns} daily price changes · SPY benchmark</p>
        {Date.parse(today) - Date.parse(risk.end) > 10 * 86_400_000 && <p role="status" className="text-sm">The latest available price is more than 10 days old.</p>}
      </div>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[
          ["Price return", `${number.format(risk.periodReturn)}%`],
          ["Annualized volatility", risk.volatility === null ? "—" : `${number.format(risk.volatility)}%`],
          ["Maximum drawdown", `${number.format(risk.drawdown)}%`],
          ["Beta vs. SPY", risk.beta === null ? "—" : number.format(risk.beta)],
        ].map(([label, value]) => <div key={label} className="rounded-lg border border-border bg-muted p-3">
          <dt className="text-sm font-medium">{label}</dt><dd className="text-xl font-semibold">{value}</dd>
        </div>)}
      </dl>
      {risk.beta === null && <p role="status" className="text-sm">Beta needs at least 20 matching stock and SPY returns with nonzero benchmark variation.</p>}
      <RiskChart points={chart} series={[{ key: "primary", label: company.ticker },
        ...(normalizedStart ? [{ key: "benchmark", label: benchmarkTicker } as const] : [])]} />
      <MarketAttribution />
    </section>;
  } catch (error) {
    console.error("Price history request failed", company.ticker, error);
    return <><p role="status">Historical prices are temporarily unavailable. Try again in a few minutes.</p><MarketAttribution /></>;
  }
}

export default async function Home({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const query = text(params.q);
  const symbol = text(params.symbol).toUpperCase();
  const results = searchCompanies(query);
  const company = companyByTicker(symbol || query.toUpperCase());
  const view = views.find(([key]) => key === params.view)?.[0] ?? "financials";
  const peerQuery = text(params.peerQuery);
  const suggestedPeers = peerQuery ? searchCompanies(peerQuery).filter(item => item.ticker !== company?.ticker) : [];
  const selectedPeer = companyByTicker(text(params.peer).toUpperCase()) ?? (suggestedPeers.length === 1 ? suggestedPeers[0] : undefined);
  const peer = selectedPeer?.cik === company?.cik ? undefined : selectedPeer;

  return <>
    <header className="border-b border-border bg-card">
      <div className="mx-auto flex max-w-5xl items-center gap-3 px-6 py-5">
        <Link href="/" aria-label="FinAgent Delta home" className="inline-flex items-center gap-3">
          <span className="grid size-9 place-items-center rounded-lg bg-primary text-primary-foreground"><ChartNoAxesCombined size={20} aria-hidden="true" /></span>
          <span className="text-lg font-semibold tracking-tight">FinAgent <span className="text-primary">Delta</span></span>
        </Link>
        <AccountMenu />
      </div>
    </header>
    <main className="mx-auto max-w-5xl space-y-6 px-6 py-10">
      <section className="space-y-4">
        <div><h1 className="text-3xl font-semibold tracking-tight">U.S. stock research</h1>
          <p className="mt-2 text-muted-foreground">Explore SEC filings, compare companies, and see what drives valuation and risk.</p></div>
        <UsCompanySearch key={query || symbol} initialQuery={query || symbol} />
      </section>
      {symbol && !company && <p role="status">No SEC-listed company was found for {symbol}.</p>}
      {company && <article className="space-y-6 rounded-xl border border-border bg-card p-5 sm:p-6">
        <div><p className="text-sm font-medium text-primary">{company.exchange} · {company.ticker}</p><h2 className="text-2xl font-semibold">{company.name}</h2></div>
        {clerkConfigured() && <>
          <Show when="signed-in">
            <AgentInvestigation key={`${company.cik}/${view === "peer" ? peer?.cik : ""}/${text(params.period)}`}
              primaryIssuerId={usIssuerId(company)} peerIssuerId={view === "peer" && peer ? usIssuerId(peer) : undefined}
              periodEnd={view === "financials" && /^\d{4}-\d{2}-\d{2}$/.test(text(params.period)) ? text(params.period) : undefined}
              baseline="yoy" />
          </Show>
          <Show when="signed-out">
            <div className="rounded-lg border border-border p-4">
              <h3 className="text-lg font-semibold">Ask FinAgent</h3>
              <p className="mt-1 text-sm text-muted-foreground">Ask about SEC filings and save your cited report.</p>
              <SignInButton mode="modal"><button className="mt-2 text-sm font-semibold text-primary hover:underline">Sign in to ask a question</button></SignInButton>
            </div>
          </Show>
        </>}
        <nav aria-label="Company analysis" className="flex flex-wrap border-b border-border">
          {views.map(([key, label]) => <Link key={key} href={companyUrl(company.ticker, key)} prefetch={false}
            aria-current={key === view ? "page" : undefined}
            className={`border-b-2 px-3 py-2 text-sm font-semibold ${key === view ? "border-primary text-primary" : "border-transparent text-muted-foreground"}`}>{label}</Link>)}
        </nav>
        {view === "peer" && <>
          <UsCompanySearch key={company.ticker} primary={company.ticker} initialQuery={peer?.ticker ?? peerQuery} />
          {peerQuery && !peer && <div className="flex flex-wrap gap-2">
            {suggestedPeers.map(item => <Link key={item.ticker} href={`${companyUrl(company.ticker, "peer")}&peer=${encodeURIComponent(item.ticker)}`}
              className="rounded-md border border-border px-3 py-1.5 text-sm">{item.ticker} · {item.name}</Link>)}
            {!suggestedPeers.length && <p role="status">No matching peer was found.</p>}
          </div>}
        </>}
        <Suspense key={`${company.ticker}/${view}/${text(params.period)}/${peer?.ticker}`} fallback={<p role="status" className="text-sm text-muted-foreground">Loading {view === "risk" ? "daily stock prices" : "SEC filings"}…</p>}>
          {view === "risk" ? <RiskWorkspace company={company} /> : view === "peer" ? <PeerWorkspace company={company} peer={peer} />
            : <FinancialWorkspace company={company} date={text(params.period)} dcf={view === "dcf"} />}
        </Suspense>
      </article>}
      {(!company || query) && <section aria-label={query ? "Search results" : "Featured companies"} className="divide-y divide-border rounded-lg border border-border bg-card">
        {results.map(item => <Link key={item.ticker} href={companyUrl(item.ticker)} prefetch={false} className="flex items-center gap-3 px-4 py-3 text-sm hover:bg-muted">
          <Building2 size={17} className="text-primary" aria-hidden="true" /> <strong>{item.ticker}</strong> {item.name}<span className="ml-auto text-muted-foreground">{item.exchange}</span>
        </Link>)}
        {!results.length && <p className="p-4 text-sm">No matching companies.</p>}
      </section>}
      <footer className="flex flex-wrap gap-4 border-t border-border pt-4 text-sm text-muted-foreground">
        <a href="https://www.sec.gov/search-filings/edgar-application-programming-interfaces" className="hover:underline">SEC EDGAR</a>
      </footer>
    </main>
  </>;
}
