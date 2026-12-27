export const statementFields = {
  "Income statement": {
    revenue: "Revenue",
    costOfRevenue: "Cost of revenue",
    grossProfit: "Gross profit",
    operatingIncome: "Operating income",
    incomeTax: "Income tax expense",
    netIncome: "Net income",
    dilutedEps: "Diluted earnings per share",
  },
  "Balance sheet": {
    cash: "Cash and equivalents",
    receivables: "Current receivables",
    inventory: "Inventory",
    currentAssets: "Current assets",
    assets: "Total assets",
    currentLiabilities: "Current liabilities",
    liabilities: "Total liabilities",
    equity: "Shareholders’ equity",
    shares: "Common shares outstanding",
  },
  "Cash-flow statement": {
    operatingCash: "Operating cash flow",
    investingCash: "Investing cash flow",
    financingCash: "Financing cash flow",
    capex: "Capital expenditure",
    dividends: "Cash dividends paid",
  },
} as const;

const tags = {
  revenue: ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"],
  costOfRevenue: ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
  grossProfit: ["GrossProfit"],
  operatingIncome: ["OperatingIncomeLoss"],
  incomeTax: ["IncomeTaxExpenseBenefit"],
  netIncome: ["NetIncomeLoss", "ProfitLoss"],
  dilutedEps: ["EarningsPerShareDiluted"],
  cash: ["CashAndCashEquivalentsAtCarryingValue"],
  receivables: ["AccountsReceivableNetCurrent", "AccountsNotesAndOtherReceivablesNetCurrent"],
  inventory: ["InventoryNet"],
  currentAssets: ["AssetsCurrent"],
  assets: ["Assets"],
  currentLiabilities: ["LiabilitiesCurrent"],
  liabilities: ["Liabilities"],
  equity: ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
  shares: ["CommonStockSharesOutstanding"],
  operatingCash: ["NetCashProvidedByUsedInOperatingActivities"],
  investingCash: ["NetCashProvidedByUsedInInvestingActivities"],
  financingCash: ["NetCashProvidedByUsedInFinancingActivities"],
  capex: ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
  dividends: ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
} satisfies Record<string, string[]>;

export type Field = keyof typeof tags;
type Observation = { accn: string; start?: string; end: string; val: number };
type Facts = Record<string, { units: Record<string, Observation[]> }>;
export type SecFacts = { cik: number; facts: Record<string, Facts> };
export type SecSubmissions = {
  cik: string;
  sic: string;
  filings: { recent: {
    accessionNumber: string[];
    primaryDocument: string[];
    form: string[];
    filingDate: string[];
    reportDate: string[];
  } };
};
export type FilingPeriod = {
  kind: "Annual" | "Quarterly";
  end: string;
  filed: string;
  source: string;
  values: Partial<Record<Field, number>>;
  cashFlowStart?: string;
  sharesDate?: string;
};

const pointInTime = new Set(Object.keys(statementFields["Balance sheet"]));
const cashFlows = new Set(Object.keys(statementFields["Cash-flow statement"]));
const datePattern = /^\d{4}-\d{2}-\d{2}$/;
const daysBetween = (start: string, end: string) => (Date.parse(end) - Date.parse(start)) / 86_400_000;

export function extractFinancials(cik: number, facts: SecFacts, submissions: SecSubmissions) {
  if (Number(facts.cik) !== cik || Number(submissions.cik) !== cik) throw new Error("SEC issuer mismatch");
  const recent = submissions.filings.recent;
  // Keep facts within their original accession so a single filing backs every displayed value.
  const periods = new Map<string, FilingPeriod>();
  for (const [index, accession] of recent.accessionNumber.entries()) {
    const form = recent.form[index];
    const annual = form === "10-K";
    if (!annual && form !== "10-Q") continue;
    const end = recent.reportDate[index];
    const filed = recent.filingDate[index];
    const document = recent.primaryDocument[index];
    if (!datePattern.test(end) || !datePattern.test(filed) || filed < end ||
        !/^\d{10}-\d{2}-\d{6}$/.test(accession) || !/^[\w.-]+\.html?$/.test(document)) continue;
    const key = `${form}/${end}`;
    if (periods.has(key)) continue;
    if ([...periods.values()].filter(period => period.kind === (annual ? "Annual" : "Quarterly")).length >= (annual ? 5 : 6)) continue;
    const values: FilingPeriod["values"] = {};
    const source = `https://www.sec.gov/Archives/edgar/data/${cik}/${accession.replaceAll("-", "")}/${document}`;
    const matching = (field: Field) => {
      const unit = field === "dilutedEps" ? "USD/shares" : field === "shares" ? "shares" : "USD";
      return tags[field].flatMap(tag => facts.facts["us-gaap"]?.[tag]?.units[unit] ?? [])
        .filter(item => item.accn === accession && Number.isFinite(item.val));
    };
    const operating = matching("operatingCash")
      .filter(item => item.end === end && item.start && daysBetween(item.start, end) >= (annual ? 300 : 63) &&
        daysBetween(item.start, end) <= 385)
      .sort((a, b) => a.start!.localeCompare(b.start!))[0];
    const cashFlowStart = operating?.start;
    for (const key of Object.keys(tags) as Field[]) {
      const item = matching(key).find(fact => {
        if (fact.end !== end) return false;
        if (pointInTime.has(key)) return !fact.start;
        if (cashFlows.has(key)) return Boolean(cashFlowStart && fact.start === cashFlowStart);
        if (!fact.start) return false;
        const days = daysBetween(fact.start, end);
        return annual ? days >= 300 && days <= 385 : days >= 63 && days <= 110;
      });
      if (item) values[key] = item.val;
    }
    let sharesDate = values.shares !== undefined ? end : undefined;
    if (values.shares === undefined) {
      const shareCount = (facts.facts.dei?.EntityCommonStockSharesOutstanding?.units.shares ?? [])
        .filter(item => item.accn === accession && !item.start && datePattern.test(item.end) &&
          item.end >= end && item.end <= filed && Number.isFinite(item.val) && item.val > 0)
        .sort((left, right) => right.end.localeCompare(left.end))[0];
      if (shareCount) {
        values.shares = shareCount.val;
        sharesDate = shareCount.end;
      }
    }
    if (Object.keys(values).length) periods.set(key, { kind: annual ? "Annual" : "Quarterly", end, filed, source, values, cashFlowStart, sharesDate });
  }
  const sic = Number(submissions.sic);
  return { periods: [...periods.values()].sort((a, b) => b.end.localeCompare(a.end)), financialSector: sic >= 6000 && sic < 7000 };
}

const ratio = (numerator: number | undefined, denominator: number | undefined, scale = 1) =>
  numerator !== undefined && denominator !== undefined && denominator > 0 ? numerator / denominator * scale : undefined;

export function financialRatios(period: FilingPeriod) {
  const v = period.values;
  return [
    { label: "Gross margin", value: ratio(v.grossProfit, v.revenue, 100), unit: "%", formula: "Gross profit ÷ revenue" },
    { label: "Operating margin", value: ratio(v.operatingIncome, v.revenue, 100), unit: "%", formula: "Operating income ÷ revenue" },
    { label: "Net margin", value: ratio(v.netIncome, v.revenue, 100), unit: "%", formula: "Net income ÷ revenue" },
    { label: "Current ratio", value: ratio(v.currentAssets, v.currentLiabilities), unit: "×", formula: "Current assets ÷ current liabilities" },
    { label: "Liabilities to assets", value: ratio(v.liabilities, v.assets, 100), unit: "%", formula: "Total liabilities ÷ total assets" },
  ];
}
