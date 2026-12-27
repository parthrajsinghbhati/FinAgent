import { redirect } from "next/navigation";

export default async function Calculators({ searchParams }: { searchParams: Promise<{ symbol?: string; view?: string }> }) {
  const params = await searchParams;
  const view = params.view === "risk" ? "risk" : "dcf";
  redirect(typeof params.symbol === "string" ? `/?${new URLSearchParams({ symbol: params.symbol, view })}` : "/");
}
