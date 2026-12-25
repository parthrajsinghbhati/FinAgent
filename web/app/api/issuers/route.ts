import { NextRequest, NextResponse } from "next/server";

const api = process.env.FINAGENT_API_URL ?? "http://127.0.0.1:8000";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.searchParams.get("q")?.slice(0, 100) ?? "";
  const params = new URLSearchParams({ q: query, limit: "8" });
  const industry = request.nextUrl.searchParams.get("industry");
  const exclude = request.nextUrl.searchParams.get("exclude");
  if (industry) params.set("industry", industry.slice(0, 100));
  if (exclude) params.set("exclude", exclude.slice(0, 40));
  try {
    const response = await fetch(`${api}/v1/issuers?${params}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(api.startsWith("https://") ? 90_000 : 5_000),
    });
    if (!response.ok) throw new Error("Catalog unavailable");
    return NextResponse.json(await response.json());
  } catch {
    return NextResponse.json({ error: "Company search is unavailable." }, { status: 503 });
  }
}
