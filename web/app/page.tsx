import Link from "next/link";
import { ArrowUpRight, Building2, ChartNoAxesCombined } from "lucide-react";
import { CompanySearch, type Issuer } from "@/components/company-search";

export const dynamic = "force-dynamic";

type Quarter = { period_start: string; period_end: string; source_mode: string; period_type: string };
type CatalogSummary = { count: number; checked_at: string | null };
type Fact = { id: number; metric: string; value: string; scale: string; official_url: string; source_mode: string; provider: string; basis: string; scope: string };
const metricLabels: Record<string, string> = {
  revenue_from_operations: "Revenue from operations",
  profit_attributable_to_owners: "Profit attributable to owners",
  basic_eps: "Basic EPS",
  basic_epu: "Basic earnings per unit",
  profit_for_period: "Profit for the period",
  bank_total_income: "Bank total income",
  bank_profit_after_tax: "Profit after tax and minority interest",
  gross_premium_income: "Gross premium income",
  gross_premiums_written: "Gross premiums written",
  insurance_profit_after_tax: "Insurance profit after tax",
};

function formatValue(fact: Fact) {
  const formatted = Number(fact.value).toLocaleString("en-IN", {
    maximumFractionDigits: 2,
    minimumFractionDigits: fact.scale === "per_share" ? 2 : 0,
  });
  return `₹${formatted}${fact.scale === "crore" ? " cr" : fact.scale === "per_unit" ? " / unit" : " / share"}`;
}

const api = process.env.FINAGENT_API_URL ?? "http://127.0.0.1:8000";

async function request(path: string, timeout = 5000) {
  const response = await fetch(`${api}${path}`, { cache: "no-store", signal: AbortSignal.timeout(timeout) });
  if (!response.ok) throw new Error("API unavailable");
  return response;
}

async function get<T>(path: string): Promise<T> {
  return (await request(path)).json();
}

export default async function Home({ searchParams }: { searchParams: Promise<{ q?: string | string[]; issuer?: string | string[]; quarter?: string | string[]; start?: string | string[] }> }) {
  const { q = "", issuer, quarter, start } = await searchParams;
  const query = (typeof q === "string" ? q : q[0] ?? "").slice(0, 100);
  let companies: Issuer[] = [];
  let quarters: Quarter[] = [];
  let selected: Issuer | undefined;
  let error = false;
  let catalog: CatalogSummary | undefined;
  let facts: Fact[] = [];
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
    if (selected) {
      const response = await request(`/v1/issuers/${selected.id}/periods`, 90000);
      quarters = await response.json();
      intakeStatus = response.headers.get("x-intake-status") ?? "";
      intakeMessage = response.headers.get("x-intake-message") ?? "";
      checkedAt = response.headers.get("x-intake-checked-at") ?? "";
      selectedQuarter = quarter
        ? quarters.find((item) => item.period_end === quarter && (!start || item.period_start === start))
        : quarters[0];
      if (selectedQuarter) facts = await get<Fact[]>(`/v1/issuers/${selected.id}/periods/${selectedQuarter.period_end}/facts?period_start=${selectedQuarter.period_start}`);
    }
  } catch {
    error = true;
  }

  return (
    <>
      <header className="border-b border-border bg-card">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-6 py-5">
          <span className="grid size-9 place-items-center rounded-lg bg-primary text-white"><ChartNoAxesCombined size={20} /></span>
          <span className="text-lg font-semibold tracking-tight">FinAgent <span className="text-primary">Delta</span></span>
          <span className="ml-auto text-sm text-muted-foreground">Research workspace</span>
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
            <h3 className="mt-6 text-sm font-medium text-muted-foreground">Indexed reporting periods</h3>
            {quarters.length ? (
              <div className="mt-3 flex flex-wrap gap-2">
                {quarters.map((item) => (
                  <Link prefetch={false} key={`${item.period_start}-${item.period_end}`}
                    href={`?q=${encodeURIComponent(query)}&issuer=${selected.id}&quarter=${item.period_end}&start=${item.period_start}`}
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
                  {facts.map((fact) => (
                    <div key={fact.id} className="rounded-lg border border-border p-4">
                      <p className="text-sm text-muted-foreground">{metricLabels[fact.metric] ?? fact.metric}</p>
                      <p className="mt-2 text-2xl font-semibold tracking-tight">{formatValue(fact)}</p>
                      {fact.source_mode === "live" && <a href={fact.official_url} target="_blank" rel="noreferrer" className="mt-3 inline-flex items-center gap-1 text-sm text-primary hover:underline">{fact.provider === "nse" ? "NSE filing" : "SEC filing"} <ArrowUpRight size={13} /></a>}
                    </div>
                  ))}
                </div>
                {!facts.some((fact) => fact.metric === "operating_margin") && <p className="mt-4 text-sm text-muted-foreground">Operating margin unavailable in the eligible statement.</p>}
              </>
            )}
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
