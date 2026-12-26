"use client";

import Link from "next/link";
import { ReportActions } from "@/components/report-actions";
import { ArrowUpRight, LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { SourceEvidence } from "@/components/source-evidence";
import { type FinancialFact, type PeriodRange, formatAmount, formatPoints, gapLabel, metricLabel } from "@/lib/financial-history";

type Trace = {
  step: number;
  node: string;
  message: string;
  action?: string;
  controller?: string;
  outcomes?: { target: string; candidate_fact_id: number | null; status: string; reason: string | null }[];
  jev_rejected?: { passage_id: number; reason: string; support: number; relevance: number; model: string }[];
};

type Finding = {
  metric: string;
  label: string;
  kind: string;
  value: string;
  scale: string;
  formula: string | null;
  fact_ids: number[];
  material_change?: boolean | null;
};

type Note = {
  claim: string;
  quote: string;
  verification: string;
  judge: { model: string; support: number; relevance: number } | null;
  passage: { passage_id: number; issuer_id: string; locator: string; section: string; official_url: string; provider: string; revision_id: number };
};

type Report = {
  findings: Finding[];
  statement_evidence?: { citation_id: string; symbol: string; metric: string; value: string; scale: string;
    period_start: string | null; period_end: string; official_url: string; locator: string }[];
  verified_facts: FinancialFact[];
  notes: Note[];
  gaps: { metric?: string; symbol?: string; slot?: string; reason: string }[];
  evidence_cutoff: string;
  pinned_revision_ids: number[];
  retries: number;
  note_mode: string;
  groq_configured: boolean;
  jev_configured: boolean;
};

export type Run = {
  id: string;
  status: "queued" | "running" | "complete" | "partial" | "failed";
  progress: string;
  attempts: number;
  request: { mode: string; primary_issuer_id: string; peer_issuer_id?: string; question: string; baseline: string; period_end?: string };
  trace: Trace[];
  report: Report | null;
  error: string | null;
};

type Goal = {
  primaryIssuerId: string;
  peerIssuerId?: string;
  period?: PeriodRange;
  baseline: "yoy" | "qoq";
};

const DEFAULT_QUESTION = "What changed in revenue and profit, and what do the financial disclosures say?";
const reasons: Record<string, string> = {
  no_candidate: "No eligible fact found",
  different_comparison_revision: "Candidate was outside the selected comparison revision",
  outside_pinned_evidence: "Evidence revision was outside the pinned source set",
  source_hash_mismatch: "Original source could not be verified",
  source_fact_mismatch: "Value or locator did not match the original disclosure",
  no_verified_causal_explanation: "The available evidence does not establish a cause for the change",
  no_verified_explanatory_passage: "No explanatory passage could be verified for the selected period",
  jev_unavailable: "Jev decision service was unavailable",
  jev_below_threshold: "Jev ruled the passage insufficiently supported or relevant",
  comparison_gap: "The comparison could not validate this metric",
  metric_mismatch: "Candidate metric did not match the target",
};

function explain(reason: string) {
  return reasons[reason] ?? gapLabel(reason);
}

function traceLabel(node: string) {
  const labels: Record<string, string> = { prepare: "Pin evidence", retrieve: "Retrieve", verify: "Verify", decide: "Decide", retry: "Targeted lookup", finalize: "Publish" };
  return labels[node] ?? node;
}

export function DecisionTrace({ trace }: { trace: Trace[] }) {
  if (!trace.length) return null;
  return (
    <details className="mt-4 rounded-lg border border-border bg-background p-4">
      <summary className="cursor-pointer text-sm font-semibold text-primary">View agent decision trace ({trace.length} steps)</summary>
      <ol className="mt-4 space-y-4 border-l border-border pl-4">
        {trace.map((event) => (
          <li key={event.step} className="text-sm">
            <p className="font-medium">{event.step}. {traceLabel(event.node)}</p>
            <p className="mt-1 text-muted-foreground">{event.message}</p>
            {event.action && <p className="mt-1 text-xs text-muted-foreground">Action {event.action.replaceAll("_", " ")} · {event.controller ?? "bounded retrieval"}</p>}
            {event.outcomes?.filter((item) => item.status === "rejected").map((item, index) => (
              <p className="mt-1 text-xs text-amber-800" key={index}>
                {item.target.replaceAll(":", " · ")} · {item.candidate_fact_id ? `Fact ${item.candidate_fact_id}` : "No candidate"} · {item.reason && explain(item.reason)}
              </p>
            ))}
            {event.jev_rejected?.map((item) => (
              <p className="mt-1 text-xs text-amber-800" key={`${item.passage_id}-${item.support}-${item.relevance}`}>Jev rejected passage {item.passage_id} · support {Math.round(item.support * 100)}% · relevance {Math.round(item.relevance * 100)}%</p>
            ))}
          </li>
        ))}
      </ol>
    </details>
  );
}

const headlineMetrics = new Set(["revenue_from_operations", "profit_attributable_to_owners", "net_profit", "operating_margin"]);

const explanationQuestion = /\b(why|explain\w*|driv(?:er|ers|e|es|ing)|drove|caus\w*|reasons?)\b/i;
const causalLanguage = /\b(due to|because|driven by|was attributable to|were attributable to|resulted from|as a result of|contributed to)\b/i;

function InvestigationSummary({ report, baseline, question }: { report: Report; baseline?: string; question?: string }) {
  const changes = report.findings.filter((finding) => headlineMetrics.has(finding.metric) &&
    ["percent", "percentage_points"].includes(finding.scale) && finding.kind !== "level");
  const headline = (changes.length ? changes : report.findings.filter((finding) => finding.kind === "level")).slice(0, 3);
  const statementCount = report.statement_evidence?.length ?? 0;
  const reasons = new Set(report.gaps.map((gap) => gap.reason));
  const asksWhy = explanationQuestion.test(question ?? "");
  const causalNote = asksWhy ? report.notes.find((note) => note.verification === "jev_supported" &&
    causalLanguage.test(note.quote) && causalLanguage.test(note.claim)) : undefined;
  const missingExplanation = (asksWhy && !causalNote) || reasons.has("no_verified_causal_explanation") || reasons.has("no_verified_explanatory_passage");
  const filingNote = causalNote ?? report.notes[0];
  return (
    <section className="rounded-xl border border-border bg-muted/30 p-4 sm:p-5" aria-labelledby="report-summary-heading">
      <h4 id="report-summary-heading" className="text-lg font-semibold">At a glance</h4>
      <p className="mt-1 text-sm text-muted-foreground">
        {statementCount ? `${statementCount} cited statement figures are related to your question.` :
          headline.length ? `These figures come from the selected filings.${baseline && changes.length ? (baseline === "qoq" ? " Changes are compared with the previous quarter." : " Changes are compared with the same period a year earlier.") : ""}` :
            "There are no verified figures to summarize for this question."}
      </p>
      {headline.length > 0 && <dl className="mt-4 grid gap-2 sm:grid-cols-3">
        {headline.map((finding) => (
          <div key={`${finding.label}:${finding.metric}`} className="rounded-lg border border-border bg-card p-3">
            <dt className="text-xs text-muted-foreground">{finding.label} · {metricLabel(finding.metric)}</dt>
            <dd className="mt-1 text-lg font-semibold tabular-nums">{finding.scale === "percentage_points" ?
              formatPoints(finding.value) : formatAmount(finding.value, finding.scale, finding.kind !== "level")}</dd>
          </div>
        ))}
      </dl>}
      {filingNote && <div className="mt-4 border-t border-border pt-3 text-sm">
        <p className="font-semibold">{causalNote ? "What contributed to the change" : asksWhy ? "Related disclosure" : "What the filing says"}</p>
        <p className="mt-1 leading-relaxed">{filingNote.claim}</p>
        <a href={filingNote.passage.official_url} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 font-medium text-primary hover:underline">Read the cited filing <ArrowUpRight size={13} /></a>
      </div>}
      {(reasons.size > 0 || missingExplanation) && <div className="mt-4 border-t border-border pt-3 text-sm">
        <p className="font-semibold">What remains unclear</p>
        <p className="mt-1 text-muted-foreground">{missingExplanation ?
          "FinAgent could not verify why the figures changed. The cited figures show the change, and the original filings may provide more context." :
          "Some figures or comparisons could not be verified. Review the gaps below before drawing a conclusion."}</p>
      </div>}
    </section>
  );
}

export function AgentReportView({ report, baseline, question }: { report: Report; baseline?: string; question?: string }) {
  const facts = new Map(report.verified_facts.map((fact) => [fact.id, fact]));
  return (
    <div className="mt-5 space-y-6">
      <InvestigationSummary report={report} baseline={baseline} question={question} />
      <details className="rounded-lg border border-border bg-background p-3">
        <summary className="cursor-pointer text-sm font-medium">Report sources and verification settings</summary>
        <p className="mt-2 text-xs text-muted-foreground">Evidence cutoff {new Date(report.evidence_cutoff).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</p>
        <p className="mt-1 text-xs text-muted-foreground">
          {report.pinned_revision_ids.length} pinned revisions · {report.verified_facts.length} verified facts · {report.retries} targeted {report.retries === 1 ? "lookup" : "lookups"}
        </p>
        <p className="mt-1 text-xs text-muted-foreground">
          {report.groq_configured ? "Groq configured" : "Local deterministic controller"} · {report.jev_configured ? "Jev evidence gate configured" : "Verbatim evidence excerpts"}
        </p>
      </details>
      {!!report.statement_evidence?.length && (
        <div>
          <h4 className="font-semibold">Statement figures related to your question</h4>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            {report.statement_evidence.map((line) => (
              <article key={line.citation_id} className="rounded-lg border border-border p-4">
                <p className="text-sm font-medium capitalize">{line.symbol} · {metricLabel(line.metric).replaceAll("_", " ")}</p>
                <p className="mt-1 text-lg font-semibold">{formatAmount(line.value, line.scale)}</p>
                <p className="text-xs text-muted-foreground">{line.period_start ? `${line.period_start} – ` : "As at "}{line.period_end}</p>
                <a href={line.official_url} className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline" target="_blank" rel="noreferrer">Open filing <ArrowUpRight size={12} /></a>
                <p className="mt-1 break-all text-xs text-muted-foreground">{line.locator}</p>
              </article>
            ))}
          </div>
        </div>
      )}
      {!!report.findings.length && (
        <div>
          <h4 className="font-semibold">Verified financial findings</h4>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            {report.findings.map((finding, index) => (
              <div key={index} className="rounded-lg border border-border p-4">
                <p className="text-xs text-muted-foreground">{finding.label} · {metricLabel(finding.metric)}</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {finding.scale === "percentage_points" ? formatPoints(finding.value) : formatAmount(finding.value, finding.scale, finding.kind !== "level")}
                </p>
                {finding.material_change && <p className="mt-1 text-xs text-muted-foreground">Material change</p>}
                <details className="mt-2 text-sm">
                  <summary className="cursor-pointer font-medium text-primary">Inputs and citations</summary>
                  {finding.formula && <p className="mt-2 text-xs text-muted-foreground">{finding.formula}</p>}
                  <div className="mt-2 space-y-2">
                    {finding.fact_ids.map((id) => facts.has(id) && <SourceEvidence key={id} title={metricLabel(facts.get(id)!.metric)} fact={facts.get(id)!} />)}
                  </div>
                </details>
              </div>
            ))}
          </div>
        </div>
      )}
      <div>
        <h4 className="font-semibold">Evidence from official filings</h4>
        {report.notes.length ? (
          <div className="mt-3 space-y-3">
            {report.notes.map((note) => (
              <article key={note.passage.passage_id} className="rounded-lg border border-border p-4">
                <p className="text-xs font-medium text-primary">
                  {note.verification === "jev_supported" ? "Jev-supported statement" : "Verified source excerpt"}
                  {note.judge && ` · ${note.judge.model} · support ${Math.round(note.judge.support * 100)}%`}
                </p>
                <p className="mt-2 text-sm leading-relaxed">{note.claim}</p>
                {note.claim !== note.quote && <blockquote className="mt-2 border-l-2 border-border pl-3 text-xs text-muted-foreground">{note.quote}</blockquote>}
                <p className="mt-2 break-all text-xs text-muted-foreground">{note.passage.section} · {note.passage.locator}</p>
                <a href={note.passage.official_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
                  Open {note.passage.provider === "nse" ? "NSE" : "SEC"} filing <ArrowUpRight size={13} />
                </a>
              </article>
            ))}
          </div>
        ) : <p className="mt-2 text-sm text-muted-foreground">No supported explanation was found in the eligible filing passages.</p>}
      </div>
      {!!report.gaps.length && (
        <details className="rounded-lg border border-amber-200 bg-amber-50 p-4">
          <summary className="cursor-pointer font-semibold text-amber-900">Evidence gaps ({report.gaps.length})</summary>
          <ul className="mt-2 space-y-1 text-sm text-amber-900">
            {report.gaps.map((gap, index) => (
              <li key={index}>{[gap.symbol, gap.metric ? metricLabel(gap.metric) : null, gap.slot?.replaceAll("_", " "), explain(gap.reason)].filter(Boolean).join(" · ")}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

export function AgentInvestigation({ primaryIssuerId, peerIssuerId, period, baseline }: Goal) {
  const [question, setQuestion] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const [pollVersion, setPollVersion] = useState(0);
  const running = starting || run?.status === "queued" || run?.status === "running";

  useEffect(() => {
    if (!run || (run.status !== "queued" && run.status !== "running")) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let failures = 0;
    const poll = async () => {
      try {
        const response = await fetch(`/api/analysis-runs/${run.id}`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error("Status unavailable");
        const next: Run = await response.json();
        if (controller.signal.aborted) return;
        failures = 0;
        setError("");
        setRun(next);
        if (next.status !== "queued" && next.status !== "running") return;
        timer = setTimeout(poll, 1500);
      } catch {
        if (controller.signal.aborted) return;
        failures++;
        if (failures < 3) timer = setTimeout(poll, 2000);
        else setError("Could not refresh the investigation status.");
      }
    };
    timer = setTimeout(poll, 900);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [run?.id, pollVersion]);

  async function start() {
    setStarting(true);
    setError("");
    setRun(null);
    try {
      const response = await fetch("/api/analysis-runs", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          mode: peerIssuerId ? "peer" : "historical", primary_issuer_id: primaryIssuerId,
          peer_issuer_id: peerIssuerId ?? null,
          period_start: period?.period_start, period_end: period?.period_end,
          baseline: peerIssuerId ? "yoy" : baseline, question: question.trim(),
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Could not start the investigation.");
      setRun(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the investigation.");
    } finally {
      setStarting(false);
    }
  }

  return (
    <section className="mt-8 border-t border-border pt-6" aria-labelledby="agent-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="agent-heading" className="text-xl font-semibold tracking-tight">Ask FinAgent</h3>
          <p className="mt-1 text-sm text-muted-foreground">{peerIssuerId ? "Ask about this comparison" : "Ask about this company"} and get a report with filing citations.{period ? ` Reporting period ends ${period.period_end}.` : " Uses the latest available filing."}</p>
        </div>
        <button type="button" onClick={start} disabled={!!running || question.trim().length < 3}
          className="flex items-center gap-2 rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-white hover:opacity-90 disabled:opacity-50">
          {running && <LoaderCircle size={16} className="animate-spin" />} {running ? "Investigating…" : "Ask FinAgent"}
        </button>
      </div>
      <label className="mt-4 block text-sm font-medium" htmlFor="agent-question">Research question</label>
      <textarea id="agent-question" placeholder={DEFAULT_QUESTION} value={question} onChange={(event) => setQuestion(event.target.value)} maxLength={500}
        className="mt-2 w-full resize-y rounded-lg border border-border bg-background p-3 text-sm outline-none focus:ring-2 focus:ring-primary" rows={2} disabled={!!running} />
      {error && <p role="alert" className="mt-3 text-sm text-red-700">{error} {run && running && <button className="font-medium underline" onClick={() => { setError(""); setPollVersion((version) => version + 1); }}>Retry status</button>}</p>}
      {run && (
        <div className="mt-4">
          <p role="status" className="text-sm font-medium capitalize text-primary">{run.status} · {traceLabel(run.progress)}</p>
          {run.error && <p className="mt-2 text-sm text-red-700">{run.error}</p>}
          <p className="mt-2 text-sm font-medium">{run.request.question}</p>
          {run.report && <AgentReportView report={run.report} baseline={run.request.baseline} question={run.request.question} />}
          <DecisionTrace trace={run.trace} />
          <Link href={`/reports/${run.id}`} className="mt-4 inline-block text-sm font-medium text-primary hover:underline">Open saved investigation</Link>
          {(run.status === "complete" || run.status === "partial") && <ReportActions runId={run.id} />}
        </div>
      )}
    </section>
  );
}
