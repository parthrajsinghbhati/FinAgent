export type FinancialFact = {
  id: number;
  metric: string;
  period_start: string;
  period_end: string;
  period_type: string;
  value: string;
  currency: string;
  scale: string;
  official_url: string;
  document_url: string | null;
  source_mode: string;
  provider: string;
  basis: string;
  scope: string;
  definition: string | null;
  row_label: string | null;
  raw_value: string | null;
  locator: string;
  accession: string;
  revision_id: number;
  content_hash: string;
  accepted_at: string | null;
};

export type PeriodRange = {
  period_start: string;
  period_end: string;
  period_type: string;
};

export const metricLabels: Record<string, string> = {
  revenue_from_operations: "Revenue from operations",
  profit_attributable_to_owners: "Profit attributable to owners",
  basic_eps: "Basic EPS",
  diluted_eps: "Diluted EPS",
  operating_income: "Operating income",
  gross_profit: "Gross profit",
  total_assets: "Total assets",
  total_liabilities: "Total liabilities",
  total_equity: "Shareholders’ equity",
  cash_equivalents: "Cash equivalents",
  operating_cash_flow: "Operating cash flow",
  investing_cash_flow: "Investing cash flow",
  financing_cash_flow: "Financing cash flow",
  purchase_ppe: "Capital expenditure",
};

const gapLabels: Record<string, string> = {
  missing_period: "No verified filing for this period",
  missing_metric: "Metric missing from this period",
  scope_mismatch: "Consolidated and standalone scope differ",
  basis_mismatch: "Accounting basis differs",
  currency_mismatch: "Reporting currency differs",
  duration_mismatch: "Reporting duration differs",
  definition_mismatch: "Metric definition differs or is unknown",
  unit_mismatch: "Measurement units are incompatible",
  conflicting_evidence: "Conflicting source values",
  no_eligible_earlier_filing: "No eligible filing published by the selected report",
  period_mismatch: "No matching reporting dates and duration",
  standalone_scope: "Consolidated results required for a peer spread",
  per_share_context: "Per-share or per-unit figures shown for individual context",
  margin_context: "Margin levels and changes are measured in percentage points",
  nonpositive_baseline: "Growth unavailable with a zero or negative baseline",
};

export function gapLabel(reason: string | null) {
  return reason ? gapLabels[reason] ?? "Verified comparison unavailable" : "";
}

export function metricLabel(metric: string) {
  return metricLabels[metric] ?? metric;
}

export function formatAmount(value: string | null, scale: string, signed = false) {
  if (value === null) return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  const formatted = Math.abs(number).toLocaleString("en-US", {
    maximumFractionDigits: 2,
    minimumFractionDigits: scale === "per_share" || scale === "per_unit" ? 2 : 0,
  });
  const sign = number < 0 ? "−" : signed && number > 0 ? "+" : "";
  if (scale === "percent") return `${sign}${formatted}%`;
  if (scale === "million") return `${sign}$${formatted}M`;
  if (scale === "per_share") return `${sign}$${formatted} / share`;
  if (scale === "per_unit") return `${sign}$${formatted} / unit`;
  return `${sign}${formatted}`;
}

export function formatValue(fact: FinancialFact) {
  return formatAmount(fact.value, fact.scale);
}

export function periodLabel(period: PeriodRange) {
  return new Date(`${period.period_end}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
  });
}

export function formatGrowth(value: string | null) {
  if (value === null) return "—";
  const number = Number(value);
  return `${number > 0 ? "+" : number < 0 ? "−" : ""}${Math.abs(number).toFixed(2)}%`;
}

export function formatPoints(value: string | null) {
  if (value === null) return "—";
  const number = Number(value);
  return `${number > 0 ? "+" : number < 0 ? "−" : ""}${Math.abs(number).toLocaleString("en-US", { maximumFractionDigits: 2 })} pp`;
}
