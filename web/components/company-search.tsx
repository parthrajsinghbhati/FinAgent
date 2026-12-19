"use client";

import { Building2, LoaderCircle, Search, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

export type Issuer = {
  id: string;
  name: string;
  symbol: string;
  nse_symbol: string;
  live_data_available: boolean;
  industry: string | null;
};

type SuggestionState = {
  query: string | null;
  companies: Issuer[];
  error: boolean;
};

export function CompanySearch({ initialQuery, initialResults }: {
  initialQuery: string;
  initialResults: Issuer[];
}) {
  const router = useRouter();
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState(initialQuery);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [results, setResults] = useState<SuggestionState>({
    query: initialQuery, companies: initialResults.slice(0, 8), error: false,
  });

  const currentQuery = query.trim();
  const pending = results.query !== currentQuery;
  const suggestions = pending ? [] : results.companies;
  const visible = open;

  useEffect(() => {
    if (!open || results.query === currentQuery) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const response = await fetch(`/api/issuers?q=${encodeURIComponent(currentQuery)}`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("Search unavailable");
        const companies: Issuer[] = await response.json();
        if (!controller.signal.aborted) {
          setResults({ query: currentQuery, companies, error: false });
        }
      } catch {
        if (!controller.signal.aborted) {
          setResults({ query: currentQuery, companies: [], error: true });
        }
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [currentQuery, open, results.query]);

  useEffect(() => {
    if (visible && activeIndex >= 0) {
      document.getElementById(`${listId}-${activeIndex}`)?.scrollIntoView({ block: "nearest" });
    }
  }, [visible, activeIndex, listId]);

  function choose(company: Issuer) {
    setQuery(company.nse_symbol);
    setOpen(false);
    setActiveIndex(-1);
    router.push(`/?q=${encodeURIComponent(company.nse_symbol)}&issuer=${encodeURIComponent(company.id)}`);
  }

  function handleChange(value: string) {
    setQuery(value);
    setOpen(true);
    setActiveIndex(-1);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (visible && activeIndex >= 0 && suggestions[activeIndex]) {
      choose(suggestions[activeIndex]);
      return;
    }
    setOpen(false);
    setActiveIndex(-1);
    router.push(`/?q=${encodeURIComponent(currentQuery)}`);
  }

  function keyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      setOpen(false);
      setActiveIndex(-1);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      if (!suggestions.length) return;
      setActiveIndex((index) => event.key === "ArrowDown"
        ? (index + 1) % suggestions.length
        : index <= 0 ? suggestions.length - 1 : index - 1);
    }
  }

  return (
    <form className="relative mt-8 flex gap-3" onSubmit={submit} role="search">
      <div className="relative flex-1">
        <div className="flex items-center gap-3 rounded-lg border border-border bg-card px-4 focus-within:ring-2 focus-within:ring-primary">
          <Search size={18} className="shrink-0 text-muted-foreground" aria-hidden="true" />
          <label htmlFor={`${listId}-input`} className="sr-only">Company name or symbol</label>
          <input
            ref={inputRef}
            id={`${listId}-input`}
            name="q"
            value={query}
            onChange={(event) => handleChange(event.target.value)}
            onFocus={() => {
              if (results.error) setResults({ query: null, companies: [], error: false });
              setOpen(true);
            }}
            onBlur={() => { setOpen(false); setActiveIndex(-1); }}
            onKeyDown={keyDown}
            placeholder="Search company name or NSE symbol"
            maxLength={100}
            autoComplete="off"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={visible}
            aria-controls={visible ? listId : undefined}
            aria-activedescendant={visible && activeIndex >= 0 ? `${listId}-${activeIndex}` : undefined}
            className="min-w-0 flex-1 bg-transparent py-3 outline-none"
          />
          {query && (
            <button
              type="button"
              aria-label="Clear search"
              className="rounded p-1 text-muted-foreground hover:bg-muted"
              onPointerDown={(event) => event.preventDefault()}
              onClick={() => { handleChange(""); inputRef.current?.focus(); }}
            ><X size={16} /></button>
          )}
        </div>
        {visible && (
          <div className="absolute z-20 mt-2 w-full overflow-hidden rounded-xl border border-border bg-card shadow-lg">
            <p className="px-4 py-3 text-xs font-medium text-muted-foreground">
              {currentQuery ? "Company suggestions" : "Browse companies"}
            </p>
            <ul id={listId} role="listbox" aria-label="Company suggestions" className="max-h-80 overflow-y-auto">
              {suggestions.map((company, index) => (
                <li
                  id={`${listId}-${index}`}
                  key={company.id}
                  role="option"
                  aria-selected={activeIndex === index}
                >
                  <button
                    type="button"
                    tabIndex={-1}
                    onPointerDown={(event) => event.preventDefault()}
                    onClick={() => choose(company)}
                    onMouseEnter={() => setActiveIndex(index)}
                    className={`flex w-full items-center gap-3 px-4 py-3 text-left ${activeIndex === index ? "bg-muted" : "hover:bg-muted"}`}
                  >
                    <Building2 size={17} className="shrink-0 text-primary" aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{company.name}</span>
                      <span className="text-xs text-muted-foreground">NSE · {company.nse_symbol}</span>
                    </span>
                    <span className={`shrink-0 text-xs ${company.live_data_available ? "text-primary" : "text-muted-foreground"}`}>
                      {company.live_data_available ? "On-demand filings" : "Catalog only"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {pending && <p role="status" className="flex items-center gap-2 px-4 pb-4 text-sm text-muted-foreground"><LoaderCircle size={15} className="animate-spin" /> Searching…</p>}
            {!pending && results.error && <p role="status" className="px-4 pb-4 text-sm text-muted-foreground">Company search is unavailable. Try again.</p>}
            {!pending && !results.error && !suggestions.length && <p role="status" className="px-4 pb-4 text-sm text-muted-foreground">No matching company found.</p>}
            {!!suggestions.length && <p className="border-t border-border px-4 py-2 text-xs text-muted-foreground">↑ ↓ Navigate · Enter Select · Esc Close</p>}
          </div>
        )}
      </div>
      <button className="rounded-lg bg-primary px-5 font-medium text-primary-foreground hover:opacity-90" type="submit">Search</button>
    </form>
  );
}
