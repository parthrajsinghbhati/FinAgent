export type DcfInputs = {
  cashFlow: number;
  growth: number;
  terminalGrowth: number;
  discount: number;
  cash?: number;
  debt?: number;
  sharesCrore?: number;
  equityCashFlow?: boolean;
};

export function calculateScenario(input: DcfInputs) {
  const { cashFlow, growth, terminalGrowth, discount, cash, debt, sharesCrore } = input;
  if ([cashFlow, growth, terminalGrowth, discount, cash ?? 0, debt ?? 0, sharesCrore ?? 1].some((n) => !Number.isFinite(n))) {
    throw new Error("Enter finite numbers for your assumptions.");
  }
  if (cashFlow <= 0) throw new Error("This constant-growth model needs a positive annual cash-flow base.");
  if (growth <= -100 || terminalGrowth <= -100 || discount <= 0 || discount <= terminalGrowth) {
    throw new Error("The discount rate must be positive and above terminal growth. Growth must be above −100%.");
  }
  if ((cash ?? 0) < 0 || (debt ?? 0) < 0 || (sharesCrore ?? 1) <= 0) {
    throw new Error("Cash and debt must be nonnegative, and the share count must be positive.");
  }
  const cashFlows = Array.from({ length: 5 }, (_, index) => cashFlow * (1 + growth / 100) ** (index + 1));
  const valueAt = (rate: number, terminal: number) => {
    if (rate <= 0 || rate <= terminal || terminal <= -100) return null;
    const power = 1 + rate / 100;
    const terminalValue = cashFlows[4] * (1 + terminal / 100) / ((rate - terminal) / 100);
    const presentValue = cashFlows.reduce((total, flow, index) => total + flow / power ** (index + 1), 0) + terminalValue / power ** 5;
    const equity = input.equityCashFlow ? presentValue : cash !== undefined && debt !== undefined ? presentValue + cash - debt : null;
    const perShare = equity !== null && sharesCrore !== undefined ? equity / sharesCrore : null;
    return [presentValue, equity ?? 0, perShare ?? 0].every(Number.isFinite) ? { presentValue, equity, perShare } : null;
  };
  const base = valueAt(discount, terminalGrowth);
  if (!base) throw new Error("The entered assumptions produce a value outside the calculator’s range.");
  const sensitivity = [-1, 0, 1].map((shift) => ({
    rate: discount + shift,
    cells: [-1, 0, 1].map((change) => valueAt(discount + shift, terminalGrowth + change)),
  }));
  return { ...base, cashFlows, sensitivity };
}

export type PricePoint = { date: string; price: number };
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

function parseDate(value: string) {
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const indian = /^(\d{1,2})[-/]([a-z]{3}|\d{1,2})[-/](\d{4})$/i.exec(value);
  if (!iso && !indian) return null;
  const year = Number(iso ? iso[1] : indian![3]);
  const rawMonth = iso ? iso[2] : indian![2];
  const month = /^\d+$/.test(rawMonth) ? Number(rawMonth) : MONTHS.indexOf(rawMonth.toLowerCase()) + 1;
  const day = Number(iso ? iso[3] : indian![1]);
  if (year < 1900 || year > 9999 || month < 1 || month > 12 || day < 1 || day > 31) return null;
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCMonth() === month - 1 && date.getUTCDate() === day ? date.toISOString().slice(0, 10) : null;
}

function csvRows(text: string) {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  let closedQuote = false;
  for (let index = 0; index < text.length; index++) {
    const char = text[index];
    if (quoted) {
      if (char === '"' && text[index + 1] === '"') { field += '"'; index++; }
      else if (char === '"') { quoted = false; closedQuote = true; }
      else field += char;
      continue;
    }
    if (char === '"' && !closedQuote && !field.trim()) { field = ""; quoted = true; continue; }
    if (char === "," || char === "\n" || char === "\r") {
      row.push(field.trim());
      field = "";
      closedQuote = false;
      if (char !== ",") {
        if (row.some(Boolean)) rows.push(row);
        row = [];
        if (char === "\r" && text[index + 1] === "\n") index++;
      }
    } else if (char === '"' || (closedQuote && !/\s/.test(char))) {
      throw new Error("A CSV field has invalid quotation marks.");
    } else if (!closedQuote) field += char;
  }
  if (quoted) throw new Error("A quoted CSV field wasn’t closed.");
  row.push(field.trim());
  if (row.some(Boolean)) rows.push(row);
  return rows;
}

export function parsePriceCsv(input: string, expectedSymbol?: string) {
  const [headers, ...rows] = csvRows(input.replace(/^\uFEFF/, ""));
  if (!headers || rows.length < 3) throw new Error("Include a header and at least three daily closing prices.");
  if (rows.length > 20_000) throw new Error("Limit each CSV to 20,000 rows.");
  const columns = headers.map((header) => header.toLowerCase().replace(/[^a-z0-9]/g, ""));
  const dateIndex = columns.findIndex((header) => ["date", "tradedate", "traddt", "timestamp", "historicalindexdate"].includes(header));
  const adjustedIndex = columns.findIndex((header) => ["adjclose", "adjustedclose", "adjustedcloseprice"].includes(header));
  const closeIndex = adjustedIndex >= 0 ? adjustedIndex : columns.findIndex((header) => ["close", "closeprice", "closingprice", "clspric", "closingindexvalue"].includes(header));
  if (dateIndex < 0 || closeIndex < 0) throw new Error("Include a Date column and a Close, Close Price, or Adjusted Close column.");
  const symbolIndex = columns.findIndex((header) => ["symbol", "tckrsymb", "ticker", "indexname"].includes(header));
  const seriesIndex = columns.findIndex((header) => ["series", "sctysrs"].includes(header));
  const identity = new Set<string>();
  const prices = new Map<string, number>();
  for (const [index, row] of rows.entries()) {
    if (row.length !== headers.length) throw new Error(`Data row ${index + 1} does not match the number of columns in the header.`);
    const symbol = row[symbolIndex]?.toUpperCase();
    if (expectedSymbol && symbol && symbol !== expectedSymbol) {
      throw new Error(`The file contains ${symbol}, but ${expectedSymbol} was selected.`);
    }
    identity.add(`${symbol ?? ""}/${row[seriesIndex]?.toUpperCase() ?? ""}`);
    if (identity.size > 1) throw new Error("Select one ticker and one trading series per CSV.");
    const date = parseDate(row[dateIndex]);
    const rawPrice = row[closeIndex].replace(/^₹\s*/, "");
    const price = /^(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?$/.test(rawPrice)
      ? Number(rawPrice.replaceAll(",", "")) : NaN;
    if (!date || !Number.isFinite(price) || price <= 0) throw new Error(`Check the date and positive closing price on data row ${index + 1}.`);
    if (prices.has(date)) throw new Error(`The file has more than one closing price for ${date}.`);
    prices.set(date, price);
  }
  const points = [...prices].sort(([left], [right]) => left.localeCompare(right)).map(([date, price]) => ({ date, price }));
  return { points, adjusted: adjustedIndex >= 0 };
}

function dailyReturns(points: PricePoint[]) {
  return points.slice(1).map((point, index) => ({
    from: points[index].date, to: point.date, value: point.price / points[index].price - 1,
  }));
}

const average = (values: number[]) => values.reduce((total, value) => total + value, 0) / values.length;

export function calculateRisk(stock: PricePoint[], benchmark?: PricePoint[]) {
  const returns = dailyReturns(stock);
  if (returns.length < 2) throw new Error("At least two daily returns are required.");
  const mean = average(returns.map((row) => row.value));
  const variance = returns.reduce((total, row) => total + (row.value - mean) ** 2, 0) / (returns.length - 1);
  let peak = stock[0].price;
  let drawdown = 0;
  const start = stock[0].date;
  const end = stock.at(-1)!.date;
  const path = stock.map((point) => {
    peak = Math.max(peak, point.price);
    drawdown = Math.max(drawdown, 1 - point.price / peak);
    return { date: point.date, primary: point.price / stock[0].price * 100 };
  });
  let beta: number | null = null;
  let paired = 0;
  if (benchmark) {
    const lookup = new Map(dailyReturns(benchmark).map((row) => [`${row.from}/${row.to}`, row.value]));
    const pairs = returns.flatMap((row) => {
      const benchmarkReturn = lookup.get(`${row.from}/${row.to}`);
      return benchmarkReturn === undefined ? [] : [[row.value, benchmarkReturn] as const];
    });
    paired = pairs.length;
    if (paired >= 20) {
      const stockMean = average(pairs.map(([value]) => value));
      const benchmarkMean = average(pairs.map(([, value]) => value));
      const benchmarkVariance = pairs.reduce((total, [, value]) => total + (value - benchmarkMean) ** 2, 0);
      const covariance = pairs.reduce((total, [stockValue, value]) => total + (stockValue - stockMean) * (value - benchmarkMean), 0);
      beta = benchmarkVariance === 0 ? null : covariance / benchmarkVariance;
    }
  }
  return { start, end, returns: returns.length, periodReturn: (stock.at(-1)!.price / stock[0].price - 1) * 100,
    volatility: returns.length >= 20 ? Math.sqrt(variance * 252) * 100 : null, drawdown: drawdown * 100, path, beta, paired };
}
