import { NextRequest, NextResponse } from "next/server";

const api = process.env.FINAGENT_API_URL ?? "http://127.0.0.1:8000";

export async function GET(_request: NextRequest, { params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(runId)) {
    return NextResponse.json({ detail: "Invalid investigation identifier." }, { status: 404 });
  }
  try {
    const response = await fetch(`${api}/v1/analysis-runs/${runId}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    return NextResponse.json(await response.json(), { status: response.status });
  } catch {
    return NextResponse.json({ detail: "Investigation status unavailable." }, { status: 503 });
  }
}
