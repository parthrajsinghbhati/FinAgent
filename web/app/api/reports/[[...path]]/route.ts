import { NextRequest, NextResponse } from "next/server";
import { privateFetch } from "@/lib/private-api";

type Context = { params: Promise<{ path?: string[] }> };

function validPath(path: string[]) {
  if (!path.length) return true;
  if (!/^[0-9a-f-]{36}$/.test(path[0])) return false;
  if (path.length === 1) return true;
  if (path.length === 2) return ["export.csv", "trace", "feedback"].includes(path[1]);
  return path.length === 3 && path[1] === "citations" && /^(fact|passage)-[0-9]+$/.test(path[2]);
}

export async function GET(request: NextRequest, { params }: Context) {
  const path = (await params).path ?? [];
  if (!validPath(path)) return NextResponse.json({ detail: "Report not found." }, { status: 404 });
  return privateFetch("/v1/reports" + (path.length ? "/" + path.join("/") : "") + request.nextUrl.search);
}

export async function POST(request: NextRequest, { params }: Context) {
  const origin = request.headers.get("origin");
  if (origin && origin !== request.nextUrl.origin) return NextResponse.json({ detail: "Invalid request origin." }, { status: 403 });
  const path = (await params).path ?? [];
  if (!validPath(path) || path.length !== 2 || path[1] !== "feedback") return NextResponse.json({ detail: "Report not found." }, { status: 404 });
  return privateFetch("/v1/reports/" + path.join("/"), {
    method: "POST", headers: { "Content-Type": "application/json" }, body: await request.text(),
  });
}
