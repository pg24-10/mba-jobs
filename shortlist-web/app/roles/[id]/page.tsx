// The page itself is drawn in the browser (view.tsx). This part runs on the server only to give
// a shared link its own title and blurb: the role's title, company and one-line summary.
import type { Metadata } from "next";
import { supabaseUrl, tidy } from "@/lib/shared";
import RoleView from "./view";

type Props = { params: Promise<{ id: string }> };

async function headline(id: string): Promise<{ title: string; company: string; summary: string | null; location_city: string | null } | null> {
  if (!/^\d+$/.test(id)) return null;
  const base = supabaseUrl();
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!;
  try {
    const res = await fetch(`${base}/rest/v1/sl_roles?id=eq.${id}&select=title,company,summary,location_city`, {
      headers: { apikey: key, Authorization: `Bearer ${key}` }, next: { revalidate: 3600 },
    });
    return res.ok ? ((await res.json())[0] ?? null) : null;
  } catch { return null; }
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const r = await headline((await params).id);
  if (!r) return { title: "This role has closed or moved" };
  const title = `${tidy(r.title, [r.location_city])} at ${r.company}`;
  const description = r.summary ?? `An open role at ${r.company}, on Shortlist.`;
  return { title, description, openGraph: { title, description, siteName: "Shortlist", type: "article" }, twitter: { card: "summary_large_image", title, description } };
}

export default function Page() {
  return <RoleView />;
}
