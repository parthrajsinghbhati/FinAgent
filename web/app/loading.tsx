export default function Loading() {
  return (
    <main className="mx-auto flex max-w-5xl items-center gap-3 px-6 py-16">
      <span className="size-5 animate-spin rounded-full border-2 border-muted border-t-primary" aria-hidden="true" />
      <p role="status" className="text-muted-foreground">Checking company disclosures…</p>
    </main>
  );
}
