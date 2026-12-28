// The site's own copy of the list, so a visitor's browser makes one fast request instead of
// paging through the database. Each database read below is kept for 600 seconds
// (`next.revalidate`), and the answer carries `s-maxage=600` so the CDN keeps it as long.
// A failed read is answered with 502 and `no-store`: Next keeps only 200 reads, so a failure
// is never kept as the list. The handler itself stays dynamic (the default for GET), so the
// build never depends on the database.
import { COLS, COMPANY_COLS, supabaseUrl } from "@/lib/shared";

const PAGE = 1000;

async function page(table: string, cols: string, n: number): Promise<unknown[]> {
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!;
  const res = await fetch(`${supabaseUrl()}/rest/v1/${table}?select=${cols}&order=id.desc&offset=${n * PAGE}&limit=${PAGE}`, {
    headers: { apikey: key, Authorization: `Bearer ${key}` }, next: { revalidate: 600 },
  });
  if (!res.ok) throw new Error(`${table} page ${n}: ${res.status} ${(await res.text()).slice(0, 300)}`);
  const rows: unknown = await res.json();
  if (!Array.isArray(rows)) throw new Error(`${table} page ${n}: not a list`);
  return rows;
}

/** Four pages at once; more only if the fourth came back full. */
async function all(table: string, cols: string) {
  const out: unknown[] = [];
  for (let from = 0; ; from += 4) {
    const got = await Promise.all([0, 1, 2, 3].map((i) => page(table, cols, from + i)));
    out.push(...got.flat());
    if (got[3].length < PAGE) return out;
  }
}

export async function GET() {
  try {
    const [rows, companies] = await Promise.all([all("sl_roles", COLS), all("sl_companies", COMPANY_COLS)]);
    if (!rows.length) throw new Error("no roles came back");
    return Response.json({ rows, companies }, { headers: { "Cache-Control": "public, max-age=0, s-maxage=600, stale-while-revalidate=600" } });
  } catch (e) {
    console.error("Shortlist list route failed:", e);
    return Response.json({ error: "unavailable" }, { status: 502, headers: { "Cache-Control": "no-store" } });
  }
}
