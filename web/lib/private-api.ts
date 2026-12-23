import { auth } from "@clerk/nextjs/server";
import { NextResponse } from "next/server";
import { clerkConfigured } from "@/lib/clerk-config";

const api = process.env.FINAGENT_API_URL ?? "http://127.0.0.1:8000";

export async function privateFetch(path: string, init: RequestInit = {}) {
  if (!clerkConfigured()) return NextResponse.json({ detail: "Account setup is pending. Configure Clerk to use investigations." }, { status: 503 });
  const session = await auth();
  const token = session.userId ? await session.getToken() : null;
  if (!token) return NextResponse.json({ detail: "Sign in to continue." }, { status: 401 });
  const headers = new Headers(init.headers);
  headers.set("Authorization", "Bearer " + token);
  try {
    const upstream = await fetch(api + path, { ...init, headers, cache: "no-store", signal: AbortSignal.timeout(10000) });
    const responseHeaders = new Headers({ "Cache-Control": "private, no-store", "Content-Type": upstream.headers.get("content-type") ?? "application/json" });
    const requestId = upstream.headers.get("x-request-id");
    if (requestId) responseHeaders.set("X-Request-ID", requestId);
    const disposition = upstream.headers.get("content-disposition");
    if (disposition) responseHeaders.set("Content-Disposition", disposition);
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch {
    return NextResponse.json({ detail: "The investigation service is unavailable. Try again." }, { status: 503 });
  }
}
