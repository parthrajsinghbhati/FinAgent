import { ArrowUpRight } from "lucide-react";
import { type FinancialFact, formatAmount, periodLabel } from "@/lib/financial-history";

export function SourceEvidence({ title, fact }: { title: string; fact: FinancialFact }) {
  return (
    <div className="rounded-lg border border-border bg-background p-3">
      <p className="text-sm font-semibold">{title}</p>
      <p className="mt-1 text-sm">{formatAmount(fact.value, fact.scale)} · {periodLabel(fact)}</p>
      <dl className="mt-2 space-y-1 text-xs leading-relaxed text-muted-foreground">
        <div><dt className="inline font-medium">Reporting basis </dt><dd className="inline">{fact.scope} · {fact.basis}</dd></div>
        {fact.raw_value && <div><dt className="inline font-medium">Original source value </dt><dd className="inline break-all">{fact.raw_value}</dd></div>}
        <div><dt className="inline font-medium">Fact ID </dt><dd className="inline">{fact.id}</dd></div>
        <div><dt className="inline font-medium">Source locator </dt><dd className="inline break-all">{fact.locator}</dd></div>
        <div><dt className="inline font-medium">Filing / revision </dt><dd className="inline break-all">{fact.accession} · {fact.revision_id}</dd></div>
        {fact.accepted_at && <div><dt className="inline font-medium">Published </dt><dd className="inline">{new Date(fact.accepted_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</dd></div>}
      </dl>
      {fact.source_mode === "live" ? (
        <a href={fact.official_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
          Open {fact.provider === "nse" ? "NSE" : "SEC"} filing <ArrowUpRight size={13} />
        </a>
      ) : <p className="mt-2 text-xs text-muted-foreground">Development fixture</p>}
    </div>
  );
}
