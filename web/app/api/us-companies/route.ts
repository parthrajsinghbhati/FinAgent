import { searchCompanies } from "@/lib/us-catalog";

export function GET(request: Request) {
  const query = new URL(request.url).searchParams.get("q")?.slice(0, 100) ?? "";
  return Response.json(searchCompanies(query, 8));
}
