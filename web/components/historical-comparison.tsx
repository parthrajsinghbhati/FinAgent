"use client";

import Link from "next/link";
import { ArrowUpRight, Info } from "lucide-react";
import { Fragment, useState } from "react";
import {
  CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  type HistoricalMetric, type HistoricalReport,
  formatAmount, formatGrowth, gapLabel, metricLabel, periodLabel,
} from "@/lib/financial-history";
import { SourceEvidence } from "@/components/source-evidence";


function changeTone(value: string | null) {
  if (value === null || Number(value) === 0) return "text-muted-foreground";
  return Number(value) > 0 ? "text-emerald-700" : "text-red-700";
}

function ComparisonDetails({ row }: { row: HistoricalMetric }) {
  return (
    <details className="mt-2 text-sm">
      <summary className="cursor-pointer font-medium text-primary hover:underline">Calculation and sources</summary>
      <div className="mt-3 space-y-3 rounded-lg border border-border bg-card p-3">
        {row.formula && row.current_value !== null && row.baseline_value !== null && (
          <div className="rounded-md bg-muted p-3 text-xs leading-relaxed">
            <p className="font-medium">Verified calculation</p>
            <p className="mt-1">{row.formula}</p>
            <p className="mt-1 break-all">Inputs: {row.current_value} and {row.baseline_value} ({row.scale})</p>
          </div>
        )}
        {row.gap_reason && <p className="text-sm text-amber-800">{gapLabel(row.gap_reason)}</p>}
        {row.growth_gap_reason && <p className="text-sm text-muted-foreground">{gapLabel(row.growth_gap_reason)}</p>}
        <div className="grid gap-2 lg:grid-cols-2">
          <SourceEvidence title="Selected period" fact={row.current} />
          {row.baseline && <SourceEvidence title="Comparison period" fact={row.baseline} />}
        </div>
        {row.prior_reported && (
          <div className="space-y-2">
            <p className="text-sm text-amber-800">The comparative value in the selected report differs from an earlier report. The calculation uses the selected report&apos;s comparative.</p>
            <SourceEvidence title="Earlier reported value" fact={row.prior_reported} />
          </div>
        )}
      </div>
    </details>
  );
}

function TrendChart({ rows, selectedMetric }: { rows: HistoricalMetric[]; selectedMetric: string }) {
  const row = rows.find((item) => item.metric === selectedMetric) ?? rows[0];
  if (!row) return null;
  const points = row.trend.map((point) => ({
    period: periodLabel(point),
    numeric: point.value === null ? null : Number(point.value),
  }));
  const valid = points.some((point) => point.numeric !== null);
  const formatAxis = (value: number) => Math.abs(value) >= 1000
    ? new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 }).format(value)
    : new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(value);

  return (
    <div className="mt-5">
      {valid ? (
        <div className="h-64 w-full min-w-0" aria-label={`${metricLabel(row.metric)} historical trend`}>
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <LineChart data={points} margin={{ top: 12, right: 14, bottom: 5, left: 4 }}>
              <CartesianGrid vertical={false} stroke="#dce5e0" strokeDasharray="3 3" />
              <XAxis dataKey="period" tick={{ fontSize: 11, fill: "#536760" }} tickLine={false} axisLine={false} />
              <YAxis tickFormatter={formatAxis} tick={{ fontSize: 11, fill: "#536760" }} tickLine={false} axisLine={false} width={65} domain={["auto", "auto"]} />
              <Tooltip formatter={(value) => [formatAmount(String(value), row.scale), metricLabel(row.metric)]} />
              <Line type="linear" dataKey="numeric" stroke="#176653" strokeWidth={2.5}
                dot={{ r: 4, fill: "#176653", stroke: "#fff", strokeWidth: 2 }}
                activeDot={{ r: 6 }} connectNulls={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : <p className="rounded-lg bg-muted p-4 text-sm text-muted-foreground">No compatible observations for this reporting window.</p>}
      <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {row.trend.map((point) => (
          <div key={point.period_end} className="rounded-lg border border-border p-3">
            <p className="text-xs text-muted-foreground">{periodLabel(point)}</p>
            <p className="mt-1 text-sm font-semibold">{formatAmount(point.value, row.scale)}</p>
            {point.gap_reason && <p className="mt-1 text-xs text-muted-foreground">{gapLabel(point.gap_reason)}</p>}
            {point.source?.source_mode === "live" && !point.gap_reason && (
              <a href={point.source.official_url} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-xs text-primary hover:underline">
                Filing <ArrowUpRight size={11} />
              </a>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export function HistoricalComparison({ report, query, peerId }: { report: HistoricalReport; query: string; peerId?: string }) {
  const [metric, setMetric] = useState(
    report.rows.find((row) => row.metric === "revenue_from_operations")?.metric ?? report.rows[0]?.metric ?? "",
  );
  const target = report.selected_period;
  const comparison = report.baseline_period;
  const quarter = target.period_type === "quarter";
  const url = `?q=${encodeURIComponent(query)}&issuer=${encodeURIComponent(report.issuer_id)}&quarter=${target.period_end}&start=${target.period_start}&view=historical${peerId ? `&peer=${encodeURIComponent(peerId)}` : ""}`;
  const activeMetric = report.rows.some((row) => row.metric === metric) ? metric : report.rows[0]?.metric ?? "";

  return (
    <section className="mt-8 border-t border-border pt-7" aria-labelledby="historical-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="historical-heading" className="text-xl font-semibold tracking-tight">Historical comparison</h3>
          <p className="mt-1 text-sm text-muted-foreground">
            {periodLabel(target)} compared with {periodLabel(comparison)}
          </p>
        </div>
        <nav aria-label="Comparison baseline" className="flex rounded-lg border border-border bg-background p-1">
          <Link href={`${url}&baseline=yoy`} prefetch={false} aria-current={report.baseline_mode === "yoy" ? "page" : undefined}
            className={`rounded-md px-3 py-2 text-sm font-medium ${report.baseline_mode === "yoy" ? "bg-primary text-white" : "text-muted-foreground hover:bg-muted"}`}>
            YoY
          </Link>
          {quarter && (
            <Link href={`${url}&baseline=qoq`} prefetch={false} aria-current={report.baseline_mode === "qoq" ? "page" : undefined}
              className={`rounded-md px-3 py-2 text-sm font-medium ${report.baseline_mode === "qoq" ? "bg-primary text-white" : "text-muted-foreground hover:bg-muted"}`}>
              QoQ
            </Link>
          )}
        </nav>
      </div>
      <div className="mt-5 overflow-x-auto rounded-xl border border-border">
        <table className="w-full min-w-[660px] border-collapse text-sm">
          <thead className="bg-background text-left text-xs font-medium text-muted-foreground">
            <tr>
              <th scope="col" className="px-4 py-3">Metric</th>
              <th scope="col" className="px-4 py-3 text-right">{periodLabel(target)}</th>
              <th scope="col" className="px-4 py-3 text-right">{periodLabel(comparison)}</th>
              <th scope="col" className="px-4 py-3 text-right">Change</th>
              <th scope="col" className="px-4 py-3 text-right">Growth</th>
            </tr>
          </thead>
          <tbody>
            {report.rows.map((row) => (
              <Fragment key={row.metric}>
              <tr className="border-t border-border align-top">
                <th scope="row" className="px-4 py-4 text-left font-medium">
                  <p>{metricLabel(row.metric)}</p>
                  {row.material_change && <p className="mt-1 text-xs font-normal text-muted-foreground">Material change</p>}
                  {row.sign_change && <p className="mt-1 text-xs font-normal text-amber-800">Sign changed</p>}
                  {row.prior_reported && <p className="mt-1 text-xs font-normal text-amber-800">Comparative differs</p>}
                </th>
                <td className="whitespace-nowrap px-4 py-4 text-right tabular-nums">{formatAmount(row.current_value, row.scale)}</td>
                <td className="whitespace-nowrap px-4 py-4 text-right tabular-nums">{formatAmount(row.baseline_value, row.scale)}</td>
                <td className={`whitespace-nowrap px-4 py-4 text-right font-medium tabular-nums ${changeTone(row.absolute_change ?? row.percentage_point_change)}`}>
                  {row.percentage_point_change !== null ? `${Number(row.percentage_point_change) > 0 ? "+" : ""}${Number(row.percentage_point_change).toLocaleString("en-IN", { maximumFractionDigits: 2 })} pp` : formatAmount(row.absolute_change, row.scale, true)}
                </td>
                <td className={`px-4 py-4 text-right font-medium tabular-nums ${changeTone(row.growth_percent)}`}>
                  {formatGrowth(row.growth_percent)}
                  {(row.gap_reason || row.growth_gap_reason) && <p className="mt-1 max-w-40 text-xs font-normal text-muted-foreground">{gapLabel(row.gap_reason ?? row.growth_gap_reason)}</p>}
                  {row.percentage_point_change !== null && <p className="mt-1 text-xs font-normal text-muted-foreground">Points change</p>}
                </td>
              </tr>
              <tr><td colSpan={5} className="px-4 pb-3"><ComparisonDetails row={row} /></td></tr>
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-7 rounded-xl border border-border bg-card p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h4 className="font-semibold">{quarter ? "Quarterly" : "Reporting-period"} trend</h4>
            <p className="mt-1 text-xs text-muted-foreground">Last four consecutive reporting periods</p>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <span className="sr-only">Trend metric</span>
            <select value={activeMetric} onChange={(event) => setMetric(event.target.value)}
              className="max-w-full rounded-lg border border-border bg-background px-3 py-2 text-sm">
              {report.rows.map((row) => <option key={row.metric} value={row.metric}>{metricLabel(row.metric)}</option>)}
            </select>
          </label>
        </div>
        <TrendChart rows={report.rows} selectedMetric={activeMetric} />
      </div>
      <p className="mt-3 flex items-start gap-2 text-xs leading-relaxed text-muted-foreground">
        <Info size={14} className="mt-0.5 shrink-0" />
        Calculations use the verified source values and compatible definitions at {new Date(report.evidence_cutoff).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST.
      </p>
    </section>
  );
}
