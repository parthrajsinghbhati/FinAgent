import Link from "next/link";
import snapshot from "@/data/open-annual.json";
import { PublicDcf, type AnnualDcfInputs } from "@/components/public-dcf";
import { PublicRisk } from "@/components/public-risk";

type AnnualRow = { year: number; values: Partial<Record<string, number>> };
type Company = { name: string; kind: string; scopes: { consolidated?: AnnualRow[]; standalone?: AnnualRow[] } };
const companies: Record<string, Company> = snapshot.companies;

export default async function Calculators({ searchParams }: { searchParams: Promise<{ symbol?: string | string[]; view?: string | string[] }> }) {
  const params = await searchParams;
  const inputSymbol = typeof params.symbol === "string" ? params.symbol.trim().toUpperCase() : "";
  const symbol = /^[A-Z0-9&_-]{1,20}$/.test(inputSymbol) ? inputSymbol : "";
  const company = Object.hasOwn(companies, symbol) ? companies[symbol] : undefined;
  const scope = company?.scopes.consolidated?.length ? "consolidated" : "standalone";
  const statement = company?.scopes[scope]?.at(-1);
  const values = statement?.values;
  const risk = params.view === "risk";
  const annual: AnnualDcfInputs | undefined = company && statement && values ? {
    year: statement.year, scope, kind: company.kind, cfo: values.cfo, capex: values.capex, cash: values.cash_and_equivalents,
    debt: values.current_borrowings !== undefined && values.non_current_borrowings !== undefined
      ? values.current_borrowings + values.non_current_borrowings : undefined,
    source: `${snapshot.source}/blob/${snapshot.revision}/data/f/${encodeURIComponent(symbol)}.json`, license: snapshot.license,
  } : undefined;
  const url = (view: string) => `/calculators?${new URLSearchParams({ view, ...(symbol ? { symbol } : {}) })}`;
  return <main className="mx-auto max-w-5xl space-y-5 px-6 py-10">
    <Link href="/" className="text-sm font-medium text-primary hover:underline">← FinAgent home</Link>
    <header>
      <h1 className="text-3xl font-semibold tracking-tight">DCF and Risk calculators</h1>
      <p className="mt-2 text-sm text-muted-foreground">Run a valuation scenario or measure historical risk using annual disclosures and your own assumptions or price files.</p>
    </header>
    <form method="get" className="flex max-w-xl items-end gap-2">
      <input type="hidden" name="view" value={risk ? "risk" : "dcf"} />
      <label className="flex-1 text-sm font-medium">NSE ticker
        <input name="symbol" defaultValue={symbol} maxLength={20} autoCapitalize="characters" placeholder="e.g. WIPRO" className="mt-1 block w-full rounded-md border border-border bg-background px-3 py-2" />
      </label>
      <button className="rounded-md bg-primary px-4 py-2 text-sm font-semibold text-white">Select ticker</button>
    </form>
    <p className="text-sm text-muted-foreground">{symbol ? `${company?.name ?? symbol}${company && company.name !== symbol ? ` · ${symbol}` : ""}` : "Choose a ticker or start with your own inputs."} <Link href={`/annual${symbol ? `?symbol=${encodeURIComponent(symbol)}` : ""}`} className="font-medium text-primary hover:underline">Browse open annual statements</Link></p>
    <nav aria-label="Calculator" className="flex gap-2 border-b border-border text-sm font-semibold">
      <Link href={url("dcf")} aria-current={!risk ? "page" : undefined} className={`border-b-2 px-4 py-2 ${!risk ? "border-primary text-primary" : "border-transparent"}`}>DCF</Link>
      <Link href={url("risk")} aria-current={risk ? "page" : undefined} className={`border-b-2 px-4 py-2 ${risk ? "border-primary text-primary" : "border-transparent"}`}>Risk</Link>
    </nav>
    {risk ? <PublicRisk key={symbol} symbol={symbol} /> : <PublicDcf key={symbol} annual={annual} />}
  </main>;
}
