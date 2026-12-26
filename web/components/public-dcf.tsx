"use client";

import { useState, type FormEvent } from "react";
import { calculateScenario } from "@/lib/research-calculators";
import { formatAmount } from "@/lib/financial-history";

export type AnnualDcfInputs = {
  year: number;
  scope: string;
  kind: string;
  cfo?: number;
  capex?: number;
  cash?: number;
  debt?: number;
  source: string;
  license: string;
};

const inputStyle = "mt-1 block w-full rounded-md border border-border bg-background px-3 py-2 text-sm";
const crore = (value: number | undefined | null) => value == null ? "—" : formatAmount(String(value), "crore");
const perShare = (value: number | null) => value === null ? "—" : formatAmount(String(value), "per_share");

export function PublicDcf({ annual }: { annual?: AnnualDcfInputs }) {
  const financialCompany = annual && annual.kind !== "core";
  const [equityCashFlow, setEquityCashFlow] = useState(Boolean(financialCompany));
  const [result, setResult] = useState<ReturnType<typeof calculateScenario>>();
  const [scenario, setScenario] = useState<{ discount: number; terminalGrowth: number; equityCashFlow: boolean }>();
  const [error, setError] = useState("");
  const publishedProxy = annual?.cfo !== undefined && annual.capex !== undefined ? annual.cfo - Math.abs(annual.capex) : undefined;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const number = (key: string) => {
      const value = data.get(key);
      return typeof value === "string" && value.trim() ? Number(value) : undefined;
    };
    setError("");
    setResult(undefined);
    try {
      const discount = number("discount") ?? NaN;
      const terminalGrowth = number("terminal") ?? NaN;
      const computed = calculateScenario({ cashFlow: number("cash-flow") ?? NaN, growth: number("growth") ?? NaN,
        terminalGrowth, discount, equityCashFlow, cash: number("cash"), debt: number("debt"), sharesCrore: number("shares") });
      setResult(computed);
      setScenario({ discount, terminalGrowth, equityCashFlow });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not calculate the valuation.");
    }
  }

  return <section className="space-y-5" aria-label="DCF calculator">
    {annual ? <div className="rounded-lg border border-border bg-muted/30 p-4">
      <h2 className="font-semibold">Annual figures on file · {annual.scope} · reporting year {annual.year}</h2>
      <dl className="mt-2 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
        {[["Operating cash flow", annual.cfo], ["Capital expenditure as reported", annual.capex], ["Cash and equivalents", annual.cash], ["Reported borrowings", annual.debt]].map(([label, value]) => <div key={label}>
          <dt className="text-muted-foreground">{label}</dt><dd className="font-medium tabular-nums">{crore(typeof value === "number" ? value : undefined)}</dd>
        </div>)}
      </dl>
      <p className="mt-2 text-sm text-muted-foreground">{financialCompany ? "Financial firms need an equity cash-flow model. Enter a positive annual cash flow to equity and use a cost of equity to discount it." : publishedProxy === undefined ? "Enter annual free cash flow. The annual dataset is missing a cash-flow or capital-spending input." : "The prefill uses operating cash flow minus capital spending as a starting proxy. Review and replace it if it differs from the free cash flow your model needs."}</p>
      <p className="mt-2 text-xs text-muted-foreground">Extracted figures can contain errors. <a className="font-medium text-primary hover:underline" href={annual.source}>PhdSatyam annual data</a> · <a className="font-medium text-primary hover:underline" href={annual.license}>CC BY 4.0</a></p>
    </div> : <p className="rounded-lg border border-border p-4 text-sm text-muted-foreground">No annual figures are available for this ticker. Enter inputs from the company’s statements to run a scenario.</p>}
    <form onSubmit={submit} className="space-y-4 rounded-lg border border-border p-4" onChange={() => { setResult(undefined); setError(""); }}>
      <label className="block max-w-md text-sm font-medium">Cash-flow model
        <select className={inputStyle} value={equityCashFlow ? "equity" : "firm"} onChange={(event) => setEquityCashFlow(event.target.value === "equity")}>
          <option value="firm">Cash flow to the firm</option><option value="equity">Cash flow to equity</option>
        </select>
      </label>
      <div key={String(equityCashFlow)} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="text-sm font-medium">Annual free cash flow (₹ crore)
          <input className={inputStyle} type="number" name="cash-flow" step="any" required defaultValue={equityCashFlow ? undefined : publishedProxy} />
        </label>
        <label className="text-sm font-medium">Annual growth (%)<input className={inputStyle} type="number" step="any" name="growth" required placeholder="e.g. 6" /></label>
        <label className="text-sm font-medium">Growth after year five (%)<input className={inputStyle} type="number" step="any" name="terminal" required placeholder="e.g. 3" /></label>
        <label className="text-sm font-medium">{equityCashFlow ? "Cost of equity (%)" : "Cost of capital / WACC (%)"}<input className={inputStyle} type="number" step="any" name="discount" required placeholder="e.g. 11" /></label>
        {!equityCashFlow && <>
          <label className="text-sm font-medium">Cash (₹ crore, optional)<input className={inputStyle} type="number" step="any" min="0" name="cash" defaultValue={annual?.cash} /></label>
          <label className="text-sm font-medium">Debt (₹ crore, optional)<input className={inputStyle} type="number" step="any" min="0" name="debt" defaultValue={annual?.debt} /></label>
        </>}
        <label className="text-sm font-medium">Shares outstanding (crore, optional)<input className={inputStyle} type="number" step="any" name="shares" /></label>
      </div>
      <button className="rounded-md bg-primary px-4 py-2 text-sm font-semibold text-white">Calculate DCF</button>
    </form>
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    {result && scenario && <section className="space-y-3 rounded-lg border border-border bg-muted/30 p-4" aria-labelledby="public-dcf-result">
      <h2 id="public-dcf-result" className="text-lg font-semibold">Five-year valuation scenario</h2>
      <dl className="grid gap-3 text-sm sm:grid-cols-3">
        <div><dt>{scenario.equityCashFlow ? "Modeled equity value" : "Modeled enterprise value"}</dt><dd className="text-xl font-semibold tabular-nums">{crore(result.presentValue)}</dd></div>
        {!scenario.equityCashFlow && <div><dt>Equity after the cash and debt adjustment</dt><dd className="font-medium tabular-nums">{crore(result.equity)}</dd></div>}
        <div><dt>Equity value per share</dt><dd className="font-medium tabular-nums">{perShare(result.perShare)}</dd></div>
      </dl>
      {result.perShare === null && <p className="text-sm text-muted-foreground">Enter shares outstanding{scenario.equityCashFlow ? "" : ", cash and debt"} to calculate a per-share estimate.</p>}
      <div className="overflow-x-auto"><table className="w-full text-right text-sm">
        <caption className="mb-2 text-left font-medium">Sensitivity · {scenario.equityCashFlow ? "equity" : "enterprise"} value in ₹ crore</caption>
        <thead><tr><th className="p-2 text-left" scope="col">Discount rate</th>{[-1, 0, 1].map((shift) => <th scope="col" className="p-2" key={shift}>{(scenario.terminalGrowth + shift).toFixed(2)}% terminal growth</th>)}</tr></thead>
        <tbody>{result.sensitivity.map((row) => <tr className="border-t border-border" key={row.rate}>
          <th scope="row" className="p-2 text-left">{row.rate.toFixed(2)}%</th>{row.cells.map((cell, index) => <td key={index} className="p-2 tabular-nums">{crore(cell?.presentValue)}</td>)}
        </tr>)}</tbody>
      </table></div>
      <p className="text-sm text-muted-foreground">This estimate uses your inputs. Higher discount rates lower the estimated value. Empty cells indicate assumptions the model cannot support.</p>
    </section>}
  </section>;
}
