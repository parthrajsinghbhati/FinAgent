import snapshot from "@/data/sec-listed-companies.json";

export const tickerPattern = /^[A-Z0-9][A-Z0-9.-]{0,14}$/;
const exchanges = new Set(["Nasdaq", "NYSE", "NYSE American", "CBOE"]);
const featured = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "COST", "JPM", "WMT", "XOM"];

export type UsCompany = { cik: number; name: string; ticker: string; exchange: string };

const companies = new Map<string, UsCompany>();
for (const [cik, name, ticker, exchange] of snapshot as [number, string, string, string][]) {
  if (exchanges.has(exchange) && tickerPattern.test(ticker) && cik > 0 && Number.isInteger(cik)) {
    companies.set(ticker, { cik, name, ticker, exchange });
  }
}

export function companyByTicker(ticker: string) {
  return companies.get(ticker);
}

export function searchCompanies(query: string, limit = 12) {
  const needle = query.trim().toLowerCase();
  if (!needle) return featured.flatMap(ticker => {
    const company = companyByTicker(ticker);
    return company ? [company] : [];
  }).slice(0, limit);
  const score = ({ ticker, name }: UsCompany) => {
    const symbol = ticker.toLowerCase();
    if (symbol === needle) return 0;
    if (symbol.startsWith(needle)) return 1;
    if (name.toLowerCase().startsWith(needle)) return 2;
    return 3;
  };
  return [...companies.values()]
    .filter(({ ticker, name }) => ticker.toLowerCase().includes(needle) || name.toLowerCase().includes(needle))
    .sort((left, right) => score(left) - score(right) || left.ticker.localeCompare(right.ticker))
    .slice(0, limit);
}

export function usIssuerId(company: UsCompany) {
  return `issuer_us_${String(company.cik).padStart(10, "0")}`;
}

export function tickerForIssuerId(identifier: string) {
  const cik = Number(identifier.replace(/^issuer_us_/, ""));
  return [...companies.values()].find(company => company.cik === cik)?.ticker ?? "U.S. issuer";
}
