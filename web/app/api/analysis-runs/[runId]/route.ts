import { NextRequest, NextResponse } from "next/server";
import { privateFetch } from "@/lib/private-api";

export async function GET(_request: NextRequest, { params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(runId)) return NextResponse.json({ detail: "Invalid investigation identifier." }, { status: 404 });
  return privateFetch("/v1/analysis-runs/" + runId);
}
