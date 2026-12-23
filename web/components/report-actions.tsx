"use client";

import { useState } from "react";
import { Download } from "lucide-react";

export function ReportActions({ runId }: { runId: string }) {
  const [message, setMessage] = useState("");
  const [status, setStatus] = useState("");
  const [sending, setSending] = useState(false);

  async function send(event: React.FormEvent) {
    event.preventDefault();
    setSending(true);
    setStatus("");
    try {
      const response = await fetch(`/api/reports/${runId}/feedback`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: message.trim() }),
      });
      if (!response.ok) throw new Error("Could not record feedback. Try again.");
      setMessage("");
      setStatus("Feedback recorded.");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not record feedback.");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="mt-6 border-t border-border pt-5">
      <a href={`/api/reports/${runId}/export.csv`} className="inline-flex items-center gap-2 rounded-lg border border-border px-4 py-2 text-sm font-medium text-primary hover:bg-muted">
        <Download size={16} /> Download cited CSV
      </a>
      <details className="mt-4">
        <summary className="cursor-pointer text-sm font-medium text-primary">Report an evidence issue</summary>
        <form onSubmit={send} className="mt-3 space-y-3">
          <label className="block text-sm" htmlFor={`feedback-${runId}`}>Describe the incorrect figure, citation or explanation</label>
          <textarea id={`feedback-${runId}`} value={message} onChange={(event) => setMessage(event.target.value)} maxLength={1500} rows={3}
            className="w-full rounded-lg border border-border bg-background p-3 text-sm" />
          <button disabled={sending || message.trim().length < 3} className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white disabled:opacity-50">Submit feedback</button>
          {status && <p role="status" className="text-sm">{status}</p>}
        </form>
      </details>
    </div>
  );
}
