"use client";

import Link from "next/link";
import { useEffect, useId, useState } from "react";
import type { UsCompany } from "@/lib/us-catalog";

export function UsCompanySearch({ initialQuery, primary }: { initialQuery: string; primary?: string }) {
  const [query, setQuery] = useState(initialQuery);
  const [matches, setMatches] = useState<{ query: string; companies: UsCompany[] }>();
  const [open, setOpen] = useState(false);
  const listId = useId();
  const needle = query.trim();
  useEffect(() => {
    if (!open || !needle) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const response = await fetch(`/api/us-companies?${new URLSearchParams({ q: needle })}`, { signal: controller.signal });
        if (!response.ok) throw new Error("Search unavailable");
        setMatches({ query: needle, companies: await response.json() });
      } catch {
        if (!controller.signal.aborted) setMatches({ query: needle, companies: [] });
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [needle, open]);

  const visible = open && !!needle && matches?.query === needle;
  const label = primary ? "Peer ticker or company name" : "Company name or ticker";
  return (
    <form action="/" role="search" aria-label={label} className="relative flex max-w-xl gap-2"
      onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}
      onKeyDown={event => { if (event.key === "Escape") setOpen(false); }}>
      {primary && <><input type="hidden" name="symbol" value={primary} /><input type="hidden" name="view" value="peer" /></>}
      <label className="flex-1 text-sm font-medium">{label}
        <input type="search" name={primary ? "peerQuery" : "q"} maxLength={100} value={query}
          onChange={event => { setQuery(event.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
          aria-controls={visible ? listId : undefined} autoComplete="off" placeholder={primary ? "e.g. MSFT" : "e.g. Apple or AAPL"}
          className="mt-1 block w-full rounded-lg border border-border bg-card px-4 py-2.5" />
      </label>
      <button className="self-end rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground">{primary ? "Compare" : "Search"}</button>
      {visible && <ul id={listId} aria-label="Company suggestions" className="absolute inset-x-0 top-full z-20 mt-1 divide-y divide-border rounded-lg border border-border bg-card shadow-lg">
        {matches.companies.filter(company => company.ticker !== primary).map(company => <li key={company.ticker}>
          <Link prefetch={false} href={primary ? `/?${new URLSearchParams({ symbol: primary, peer: company.ticker, view: "peer" })}`
            : `/?symbol=${encodeURIComponent(company.ticker)}`} className="block px-4 py-2.5 text-sm hover:bg-muted">
            <strong>{company.ticker}</strong> · {company.name}
          </Link>
        </li>)}
      </ul>}
    </form>
  );
}
