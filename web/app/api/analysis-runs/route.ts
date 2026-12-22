import { NextRequest, NextResponse } from "next/server";

const api = process.env.FINAGENT_API_URL ?? "http://127.0.0.1:8000";

export async function POST(request: NextRequest) {
  try {
    const goal = await request.json();
    const response = await fetch(`${api}/v1/analysis-runs`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": request.headers.get("idempotency-key") ?? crypto.randomUUID(),
      },
      body: JSON.stringify(goal),
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    return NextResponse.json(await response.json(), { status: response.status });
  } catch {
    return NextResponse.json({ detail: "Could not start the investigation." }, { status: 503 });
  }
}
