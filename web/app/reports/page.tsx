import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { AccountMenu } from "@/components/account-menu";
import { tickerForIssuerId } from "@/lib/us-catalog";
import { privateFetch } from "@/lib/private-api";

export const dynamic = "force-dynamic";

type HistoryItem = {
  id: string; status: string; created_at: string;
  request: { primary_issuer_id: string; peer_issuer_id?: string; mode: string; question: string };
  selected_period?: { period_start: string; period_end: string };
};

export default async function Reports({ searchParams }: { searchParams: Promise<{ page?: string }> }) {
  const page = Math.max(1, Math.min(1000, Math.floor(Number((await searchParams).page) || 1)));
  const response = await privateFetch(`/v1/analysis-runs?limit=21&offset=${(page - 1) * 20}`);
  const result = await response.json();
  const rows: HistoryItem[] = response.ok ? result : [];
  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <div className="flex items-center gap-4"><Link href="/" className="text-sm font-semibold text-primary">← Research workspace</Link><AccountMenu /></div>
      <h1 className="mt-10 text-3xl font-semibold tracking-tight">My investigations</h1>
      <p className="mt-2 text-sm text-muted-foreground">Reopen your original evidence, decision trace and exports.</p>
      {!response.ok && <p className="mt-8 rounded-lg border border-border p-5 text-sm">{result.detail ?? "History unavailable."}</p>}
      {response.ok && rows.length === 0 && <p className="mt-8 rounded-lg border border-border p-5 text-sm">No investigations yet. Search for a company to start one.</p>}
      <div className="mt-6 divide-y divide-border rounded-xl border border-border bg-card">
        {rows.slice(0, 20).map((row) => (
          <Link key={row.id} href={`/reports/${row.id}`} className="flex items-center gap-4 p-5 hover:bg-muted">
            <div className="min-w-0 flex-1">
              <p className="text-xs capitalize text-muted-foreground">{row.request.mode} · {new Date(row.created_at).toLocaleDateString("en-US")} {row.selected_period && `· Period ended ${row.selected_period.period_end}`}</p>
              <p className="mt-1 font-medium">{row.request.question}</p>
              <p className="mt-1 text-xs text-muted-foreground">{tickerForIssuerId(row.request.primary_issuer_id)}{row.request.peer_issuer_id && " / " + tickerForIssuerId(row.request.peer_issuer_id)}</p>
            </div>
            <span className="rounded-full border border-border px-3 py-1 text-xs capitalize">{row.status}</span>
            <ArrowUpRight size={16} />
          </Link>
        ))}
      </div>
      <div className="mt-4 flex gap-4 text-sm font-medium text-primary">
        {page > 1 && <Link href={`/reports?page=${page - 1}`}>Previous</Link>}
        {rows.length > 20 && <Link href={`/reports?page=${page + 1}`}>Next</Link>}
      </div>
    </main>
  );
}
