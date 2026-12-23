import { NextRequest, NextResponse } from "next/server";
import { privateFetch } from "@/lib/private-api";

export async function GET(request: NextRequest) {
  return privateFetch("/v1/analysis-runs" + request.nextUrl.search);
}

export async function POST(request: NextRequest) {
  const origin = request.headers.get("origin");
  if (origin && origin !== request.nextUrl.origin) return NextResponse.json({ detail: "Invalid request origin." }, { status: 403 });
  return privateFetch("/v1/analysis-runs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": request.headers.get("idempotency-key") ?? crypto.randomUUID(),
    },
    body: await request.text(),
  });
}
