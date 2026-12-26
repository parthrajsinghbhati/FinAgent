"use client";

import { useEffect, useState } from "react";
import { AgentReportView, DecisionTrace, type Run } from "@/components/agent-investigation";
import { ReportActions } from "@/components/report-actions";

export function SavedInvestigation({ initial }: { initial: Run }) {
  const [run, setRun] = useState(initial);
  const [error, setError] = useState("");
  const pending = run.status === "queued" || run.status === "running";
  useEffect(() => {
    if (!pending) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const response = await fetch(`/api/analysis-runs/${initial.id}`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error("Could not refresh status.");
        const next: Run = await response.json();
        if (controller.signal.aborted) return;
        setRun(next);
        setError("");
        if (next.status === "queued" || next.status === "running") timer = setTimeout(refresh, 2000);
      } catch {
        if (!controller.signal.aborted) {
          setError("Could not refresh status. Retrying…");
          timer = setTimeout(refresh, 4000);
        }
      }
    }
    timer = setTimeout(refresh, 1500);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [initial.id, pending]);

  return (
    <section className="mt-8 rounded-xl border border-border bg-card p-6">
      <p className="text-xs capitalize text-muted-foreground">{run.request.mode} · {run.request.baseline.toUpperCase()}</p>
      <h1 className="mt-2 text-2xl font-semibold">{run.request.question}</h1>
      <p role="status" className="mt-3 text-sm font-medium capitalize text-primary">{run.status} · {run.progress}</p>
      {run.attempts > 1 && <p className="mt-1 text-xs text-muted-foreground">Recovered after {run.attempts - 1} interrupted attempts.</p>}
      {(error || run.error) && <p role="alert" className="mt-2 text-sm text-red-700">{error || run.error}</p>}
      {run.report && <AgentReportView report={run.report} baseline={run.request.baseline} question={run.request.question} />}
      <DecisionTrace trace={run.trace} />
      {(run.status === "complete" || run.status === "partial") && <ReportActions runId={run.id} />}
    </section>
  );
}
