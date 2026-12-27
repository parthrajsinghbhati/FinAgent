"use client";

import { useState } from "react";
import { calculateScenario } from "@/lib/research-calculators";

const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 });
const billions = (value: number) => `${currency.format(value / 1e9)}B`;

export function UsDcf({ base, shares, source, end }: { base: number; shares?: number; source: string; end: string }) {
  const [growth, setGrowth] = useState("5");
  const [terminal, setTerminal] = useState("2");
  const [discount, setDiscount] = useState("10");
  let scenario: ReturnType<typeof calculateScenario> | undefined;
  let error: string | undefined;
  try {
    if (![growth, terminal, discount].every(value => value.trim())) throw new Error("Enter all three assumptions.");
    scenario = calculateScenario({ cashFlow: base, equityCashFlow: true, shares,
      growth: Number(growth), terminalGrowth: Number(terminal), discount: Number(discount) });
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "The scenario is unavailable.";
  }
  const fields = [
    { label: "Annual cash-flow growth (%)", value: growth, update: setGrowth },
    { label: "Terminal growth (%)", value: terminal, update: setTerminal },
    { label: "Equity discount rate (%)", value: discount, update: setDiscount },
  ];
  return <section className="space-y-4">
    <h2 className="text-xl font-semibold">Discounted cash flow</h2>
    <p className="text-sm text-muted-foreground">Starting cash flow is {billions(base)}, calculated as operating cash flow less capital spending. <a href={source} className="text-primary hover:underline">SEC filing for {end}</a>. The default rates are editable scenario assumptions.</p>
    <div className="grid gap-3 sm:grid-cols-3">
      {fields.map(({ label, value, update }) => <label key={label} className="text-sm font-medium">{label}
        <input type="number" step="0.1" value={value} onChange={event => update(event.target.value)}
          className="mt-1 block w-full rounded-md border border-border bg-background px-3 py-2" />
      </label>)}
    </div>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {scenario && <>
      <div className="rounded-lg border border-border bg-muted p-4" aria-live="polite">
        <p className="text-sm font-medium">{scenario.perShare === null ? "Estimated equity value" : "Estimated equity value per share"}</p>
        <strong className="mt-1 block text-2xl">{scenario.perShare === null ? billions(scenario.presentValue) : currency.format(scenario.perShare)}</strong>
      </div>
      <div className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full text-right text-sm">
          <caption className="p-3 text-left font-medium">Sensitivity to discount rate and terminal growth</caption>
          <thead><tr className="bg-muted"><th scope="col" className="p-3 text-left">Discount rate</th>
            {[-1, 0, 1].map(change => <th scope="col" key={change} className="p-3">{(Number(terminal) + change).toFixed(1)}% growth</th>)}</tr></thead>
          <tbody>{scenario.sensitivity.map(row => <tr className="border-t border-border" key={row.rate}>
            <th scope="row" className="p-3 text-left">{row.rate.toFixed(1)}%</th>
            {row.cells.map((cell, index) => <td key={index} className="p-3 tabular-nums">{!cell ? "—" : cell.perShare === null ? billions(cell.presentValue) : currency.format(cell.perShare)}</td>)}
          </tr>)}</tbody>
        </table>
      </div>
    </>}
    <p className="text-xs text-muted-foreground">Five-year scenario using reported cash flow as an equity cash-flow proxy. The model excludes future net borrowing and assumes the same growth rate for the first five years. Per-share estimates use total reported common shares when available.</p>
  </section>;
}
