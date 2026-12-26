import Link from "next/link";
import snapshot from "@/data/open-annual.json";
import { formatAmount } from "@/lib/financial-history";

type Scope = "consolidated" | "standalone";
type Statement = { year: number; calendarYear: boolean; values: Partial<Record<string, number>> };
type Company = { name: string; scopes: Partial<Record<Scope, Statement[]>> };
type Params = Promise<Record<string, string | string[] | undefined>>;

const companies: Record<string, Company> = snapshot.companies;
const sections = [
  ["income", "Income statement"],
  ["balance", "Balance sheet"],
  ["cash", "Cash-flow statement"],
] as const;
const featured = ["RELIANCE", "TCS", "INFY", "WIPRO", "HDFCBANK", "ICICIBANK", "LT", "SBIN"];

function text(value: string | string[] | undefined) {
  return typeof value === "string" ? value.slice(0, 100).trim() : "";
}

function getCompany(symbol: string) {
  return Object.hasOwn(companies, symbol) ? companies[symbol] : undefined;
}

function findCompanies(query: string) {
  if (!query) return featured.filter((symbol) => getCompany(symbol)).map((symbol) => [symbol, companies[symbol]] as const);
  const needle = query.toLowerCase();
  return Object.entries(companies)
    .filter(([symbol, company]) => symbol.toLowerCase().includes(needle) || company.name.toLowerCase().includes(needle))
    .sort(([left], [right]) => Number(right.toLowerCase() === needle) - Number(left.toLowerCase() === needle) || left.localeCompare(right))
    .slice(0, 30);
}

function periodLabel(statement: Statement) {
  return statement.calendarYear ? `Calendar ${statement.year}` : `FY ending ${statement.year}`;
}

function displayValue(key: string, value: number | undefined) {
  return value === undefined ? "—" : formatAmount(String(value), key === "eps_basic" ? "per_share" : "crore");
}

export default async function OpenAnnual({ searchParams }: { searchParams: Params }) {
  const params = await searchParams;
  const query = text(params.q);
  const symbol = text(params.symbol).toUpperCase();
  const company = getCompany(symbol);
  const scopes = (["consolidated", "standalone"] as const).filter((item) => company?.scopes[item]?.length);
  const scope = scopes.find((item) => item === params.scope) ?? scopes[0];
  const statements = scope ? [...(company?.scopes[scope] ?? [])].reverse() : [];
  const results = findCompanies(query);
  const sourceRevision = `${snapshot.source}/tree/${snapshot.revision}`;

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <Link href="/" className="text-sm font-medium text-primary hover:underline">← FinAgent home</Link>
      <h1 className="mt-4 text-3xl font-semibold tracking-tight">Open annual statements</h1>
      <p className="mt-2 text-sm text-muted-foreground">Browse extracted income, balance-sheet, and cash-flow figures for {Object.keys(companies).length.toLocaleString("en-IN")} companies. Figures are in ₹ crore unless stated otherwise.</p>
      <form method="get" className="mt-5 flex max-w-lg items-end gap-2" role="search">
        <label className="flex-1 text-sm font-medium">Company name or ticker
          <input type="search" name="q" defaultValue={query} maxLength={100} className="mt-1 block w-full rounded-md border border-border bg-background px-3 py-2" />
        </label>
        <button className="rounded-md bg-primary px-4 py-2 text-sm font-semibold text-white">Search</button>
      </form>
      {symbol && !company && <p role="status" className="mt-5 text-sm">No eligible annual statement was found for {symbol}. Search by company name to check for a historical ticker.</p>}
      {company && scope && (
        <section className="mt-7 space-y-5" aria-labelledby="annual-company">
          <div>
            <h2 id="annual-company" className="text-xl font-semibold">{company.name} · {symbol}</h2>
            <div className="mt-2 flex gap-4 text-sm font-medium text-primary">
              <Link href={`/calculators?symbol=${encodeURIComponent(symbol)}&view=dcf`} className="hover:underline">Run a DCF scenario</Link>
              <Link href={`/calculators?symbol=${encodeURIComponent(symbol)}&view=risk`} className="hover:underline">Calculate risk from a CSV</Link>
            </div>
            <p className="mt-1 text-sm text-muted-foreground">{scope === "consolidated" ? "Consolidated" : "Standalone"} statements. Each column is a separate reporting year.</p>
            {scopes.length > 1 && <nav aria-label="Reporting scope" className="mt-3 flex gap-2">
              {scopes.map((item) => <Link key={item} aria-current={item === scope ? "page" : undefined}
                href={`/annual?${new URLSearchParams({ symbol, scope: item, ...(query ? { q: query } : {}) })}`}
                className={`rounded-md border px-3 py-1.5 text-sm capitalize ${item === scope ? "border-primary text-primary" : "border-border"}`}>{item}</Link>)}
            </nav>}
          </div>
          {sections.map(([section, label]) => {
            const rows = snapshot.fields.filter(([key, , group]) => group === section && statements.some((statement) => key in statement.values));
            return <section key={section} aria-labelledby={`annual-${section}`}>
              <h3 id={`annual-${section}`} className="font-semibold">{label}</h3>
              {rows.length ? <div className="mt-2 overflow-x-auto rounded-lg border border-border">
                <table className="w-full min-w-max text-sm">
                  <thead className="bg-muted"><tr><th scope="col" className="p-3 text-left">Measure</th>
                    {statements.map((statement) => <th key={statement.year} scope="col" className="p-3 text-right">{periodLabel(statement)}</th>)}
                  </tr></thead>
                  <tbody>{rows.map(([key, label]) => <tr key={key} className="border-t border-border">
                    <th scope="row" className="p-3 text-left font-medium">{label}</th>
                    {statements.map((statement) => <td key={statement.year} className="p-3 text-right tabular-nums">{displayValue(key, statement.values[key])}</td>)}
                  </tr>)}</tbody>
                </table>
              </div> : <p className="mt-1 text-sm text-muted-foreground">This section is unavailable in the selected dataset.</p>}
            </section>;
          })}
        </section>
      )}
      {(query || !company) && <section className="mt-7" aria-labelledby="annual-results">
        <h2 id="annual-results" className="text-lg font-semibold">{query ? "Company matches" : "Featured companies"}</h2>
        {results.length ? <ul className="mt-2 divide-y divide-border rounded-lg border border-border">
          {results.map(([ticker, item]) => <li key={ticker}>
            <Link href={`/annual?${new URLSearchParams({ symbol: ticker, ...(query ? { q: query } : {}) })}`} className="block px-4 py-3 text-sm hover:bg-muted">
              <span className="font-medium">{ticker}</span> · {item.name}
            </Link>
          </li>)}
        </ul> : <p className="mt-2 text-sm text-muted-foreground">No matching companies.</p>}
      </section>}
      <p className="mt-7 border-t border-border pt-4 text-sm text-muted-foreground">
        Data by <a href={sourceRevision} className="font-medium text-primary hover:underline">PhdSatyam, NSE Annual Report Data</a>, licensed under <a href={snapshot.license} className="font-medium text-primary hover:underline">CC BY 4.0</a>. FinAgent shows selected fields and up to five years per reporting scope, excluding years flagged by the publisher. The figures are automatically extracted and can contain errors. <a href="https://phdsatyam.github.io/Phddata/about.html" className="font-medium text-primary hover:underline">See the publisher’s quality notes</a>.
      </p>
    </main>
  );
}
