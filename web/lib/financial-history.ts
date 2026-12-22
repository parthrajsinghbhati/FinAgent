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

export type TrendPoint = PeriodRange & {
  value: string | null;
  source: FinancialFact | null;
  gap_reason: string | null;
};

export type HistoricalMetric = {
  metric: string;
  scale: string;
  current: FinancialFact;
  baseline: FinancialFact | null;
  current_value: string | null;
  baseline_value: string | null;
  absolute_change: string | null;
  growth_percent: string | null;
  percentage_point_change: string | null;
  gap_reason: string | null;
  current_gap_reason: string | null;
  growth_gap_reason: string | null;
  sign_change: boolean;
  material_change: boolean | null;
  prior_reported: FinancialFact | null;
  formula: string | null;
  trend: TrendPoint[];
};

export type HistoricalReport = {
  issuer_id: string;
  selected_period: PeriodRange;
  baseline_period: PeriodRange;
  baseline_mode: "yoy" | "qoq";
  evidence_cutoff: string;
  rows: HistoricalMetric[];
};

export const metricLabels: Record<string, string> = {
  revenue_from_operations: "Revenue from operations",
  profit_attributable_to_owners: "Profit attributable to owners",
  basic_eps: "Basic EPS",
  basic_epu: "Basic earnings per unit",
  profit_for_period: "Profit for the period",
  operating_margin: "Operating margin",
  bank_total_income: "Bank total income",
  bank_profit_after_tax: "Profit after tax and minority interest",
  gross_premium_income: "Gross premium income",
  gross_premiums_written: "Gross premiums written",
  insurance_profit_after_tax: "Insurance profit after tax",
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
  const formatted = Math.abs(number).toLocaleString("en-IN", {
    maximumFractionDigits: 2,
    minimumFractionDigits: scale === "per_share" || scale === "per_unit" ? 2 : 0,
  });
  const sign = number < 0 ? "−" : signed && number > 0 ? "+" : "";
  if (scale === "percent") return `${sign}${formatted}%`;
  if (scale === "crore") return `${sign}₹${formatted} cr`;
  if (scale === "per_share") return `${sign}₹${formatted} / share`;
  if (scale === "per_unit") return `${sign}₹${formatted} / unit`;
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

export type PeerSubject = {
  issuer_id: string;
  name: string;
  nse_symbol: string;
  industry: string | null;
  intake_status: string;
  checked_at: string | null;
  intake_message: string | null;
  has_selected_period: boolean;
};

export type PeerValue = {
  source: FinancialFact | null;
  value: string | null;
  scale: string | null;
  gap_reason: string | null;
  yoy_percent: string | null;
  yoy_change_pp: string | null;
  yoy_gap_reason: string | null;
  prior_year_source: FinancialFact | null;
  prior_year_value: string | null;
  prior_reported: FinancialFact | null;
};

export type PeerMetric = {
  metric: string;
  primary: PeerValue;
  peer: PeerValue;
  spread: string | null;
  spread_scale: string | null;
  spread_gap_reason: string | null;
  growth_spread_pp: string | null;
  growth_spread_gap_reason: string | null;
};

export type PeerReport = {
  primary: PeerSubject;
  peer: PeerSubject;
  selected_period: PeriodRange;
  prior_year_period: PeriodRange;
  earlier_common_periods: PeriodRange[];
  evidence_cutoff: string;
  rows: PeerMetric[];
};

export function formatPoints(value: string | null) {
  if (value === null) return "—";
  const number = Number(value);
  return `${number > 0 ? "+" : number < 0 ? "−" : ""}${Math.abs(number).toLocaleString("en-IN", { maximumFractionDigits: 2 })} pp`;
}
