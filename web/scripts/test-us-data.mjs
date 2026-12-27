import assert from "node:assert/strict";
import test from "node:test";
import { extractFinancials, financialRatios } from "../lib/sec-financials.ts";
import { splitAdjustedPrices } from "../lib/us-market.ts";

test("takes quarterly revenue and fiscal year-to-date cash flow from the same filing", () => {
  const accn = "0000320193-25-000001";
  const end = "2025-06-28";
  const q = { accn, end, start: "2025-03-30" };
  const ytd = { accn, end, start: "2024-09-29" };
  const usd = (...facts) => ({ units: { USD: facts } });
  const facts = { cik: 320193, facts: { "us-gaap": {
    RevenueFromContractWithCustomerExcludingAssessedTax: usd({ ...ytd, val: 300 }, { ...q, val: 105 }, { ...q, accn: "wrong", val: 110 }),
    OperatingIncomeLoss: usd({ ...q, val: 21 }),
    NetCashProvidedByUsedInOperatingActivities: usd({ ...q, val: 20 }, { ...ytd, val: 80 }),
    PaymentsToAcquirePropertyPlantAndEquipment: usd({ ...q, val: 5 }, { ...ytd, val: 17 }),
    Assets: usd({ accn, end, val: 400 }),
  } } };
  const filings = { cik: "0000320193", sic: "3571", filings: { recent: {
    accessionNumber: [accn], form: ["10-Q"], primaryDocument: ["aapl.htm"], filingDate: ["2025-07-30"], reportDate: [end],
  } } };
  const { periods: [period], financialSector } = extractFinancials(320193, facts, filings);
  assert.equal(financialSector, false);
  assert.equal(period.kind, "Quarterly");
  assert.equal(period.cashFlowStart, ytd.start);
  assert.deepEqual(period.values, { revenue: 105, operatingIncome: 21, assets: 400, operatingCash: 80, capex: 17 });
  assert.equal(financialRatios(period).find(ratio => ratio.label === "Operating margin").value, 20);
  assert.match(period.source, /320193\/000032019325000001\/aapl.htm$/);
  assert.throws(() => extractFinancials(123, facts, filings), /issuer mismatch/);
});

test("adjusts earlier prices even when split events have separate rows", () => {
  const close = (date, price) => ({ act_symbol: "AAPL", date, close: price, to_factor: null, for_factor: null });
  const split = (date, to, from) => ({ act_symbol: "AAPL", date, close: null, to_factor: to, for_factor: from });
  const series = [
    close("2025-01-01", "100"), split("2025-01-03", "2", "1"), close("2025-01-03", "55"),
    split("2025-01-04", "2", "1"), close("2025-01-05", "29"), { ...close("2025-01-03", "70"), act_symbol: "SPY" },
  ];
  assert.deepEqual(splitAdjustedPrices(series, "AAPL").map(point => point.price), [25, 27.5, 29]);
  assert.throws(() => splitAdjustedPrices([split("2025-01-04", "2", "0")], "AAPL"), /Invalid split/);
});
