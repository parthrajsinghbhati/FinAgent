import Link from "next/link";
import { notFound } from "next/navigation";
import { AccountMenu } from "@/components/account-menu";
import { SavedInvestigation } from "@/components/saved-investigation";
import { privateFetch } from "@/lib/private-api";

export const dynamic = "force-dynamic";

export default async function SavedReport({ params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(runId)) notFound();
  const response = await privateFetch("/v1/analysis-runs/" + runId);
  if (response.status === 404) notFound();
  const data = await response.json();
  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <div className="flex items-center gap-4"><Link href="/reports" className="text-sm font-semibold text-primary">← My investigations</Link><AccountMenu /></div>
      {response.ok ? <SavedInvestigation initial={data} /> : <p className="mt-8 rounded-lg border border-border p-5">{data.detail ?? "Report unavailable."}</p>}
    </main>
  );
}
