import { NextRequest, NextResponse } from "next/server";

const api = process.env.FINAGENT_API_URL ?? "http://127.0.0.1:8000";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.searchParams.get("q")?.slice(0, 100) ?? "";
  try {
    const response = await fetch(`${api}/v1/issuers?q=${encodeURIComponent(query)}&limit=8`, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error("Catalog unavailable");
    return NextResponse.json(await response.json());
  } catch {
    return NextResponse.json({ error: "Company search is unavailable." }, { status: 503 });
  }
}
