"use client";
// Everything the site reads comes from Supabase with the public key, which can see
// only roles that passed the check and only the columns granted in 014_shortlist.sql.
import { createClient } from "@supabase/supabase-js";
import { useEffect, useState } from "react";

const sb = createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!.replace(/\/rest\/v1\/?$/, "").replace(/\/$/, ""), process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!, {
  auth: { persistSession: false, autoRefreshToken: false },
});

export type Role = {
  id: number; company_id: number; company: string; title: string; location_city: string | null;
  work_mode: string | null; links: string[]; posted_at: string | null; first_seen_at: string;
  experience_min: number | null; experience_max: number | null; role_type: string; summary: string | null;
};
export type Company = { id: number; name: string; company_key: string; sector: string };

// Same keys and names as config/shortlist.yaml.
export const ROLE_TYPES: Record<string, string> = {
  leadership_programme: "Leadership programmes",
  founders_office: "Founder's office",
  strategy_office: "Strategy & CEO's office",
  product: "Product",
  finance: "Banking, investing & finance",
  consulting: "Consulting",
  business_growth: "Business, category & growth",
  program_ops: "Programmes & operations",
};
export const SECTORS: Record<string, string> = {
  CON: "Consulting", FIN: "Banking & investing", BFS: "Financial services & fintech",
  TEC: "Tech & internet", ITS: "Tech services & capability centres", CPG: "Consumer & retail",
  HLT: "Healthcare & pharma", IND: "Industrials, energy & logistics", CGL: "Conglomerates",
  MED: "Media", RE: "Real estate & infrastructure", SOC: "Policy & social impact",
};

const COLS = "id,company_id,company,title,location_city,work_mode,links,posted_at,first_seen_at,experience_min,experience_max,role_type,summary";

async function all<T>(table: string, cols: string, order: string): Promise<T[]> {
  const out: T[] = [];
  for (let from = 0; ; from += 1000) {
    const { data, error } = await sb.from(table).select(cols).order(order, { ascending: false }).range(from, from + 999);
    if (error) throw new Error(error.message);
    out.push(...((data ?? []) as unknown as T[]));
    if (!data || data.length < 1000) return out;
  }
}

let cache: Promise<{ roles: Role[]; companies: Company[] }> | null = null;
function load() {
  cache ??= Promise.all([all<Role>("sl_roles", COLS, "id"), all<Company>("sl_companies", "id,name,company_key,sector", "id")])
    .then(([roles, companies]) => ({ roles: mix(roles), companies }));
  cache.catch(() => { cache = null; });
  return cache;
}

/** Companies take turns, A to Z, so one large employer never fills the page: every company's
 *  first role (by title), then every company's second, and so on. */
function mix(roles: Role[]) {
  const sorted = [...roles].sort((a, b) => a.company.localeCompare(b.company) || a.title.localeCompare(b.title) || a.id - b.id);
  const turn = new Map<number, number>(), seen = new Map<number, number>();
  for (const r of sorted) { const n = seen.get(r.company_id) ?? 0; turn.set(r.id, n); seen.set(r.company_id, n + 1); }
  return sorted.sort((a, b) => turn.get(a.id)! - turn.get(b.id)! || a.company.localeCompare(b.company));
}

export type Detail = {
  duties: string[]; looking_for: string[]; key_skills: string[];
  salary_min_lpa: number | null; salary_max_lpa: number | null; employment_type: string | null;
};
/** The breakdown shown on a job page. Roles found only on a company's own board have none yet. */
export async function detail(role: number): Promise<Detail | null> {
  const { data, error } = await sb.rpc("sl_role_detail", { role });
  if (error) throw new Error(error.message);
  return (data as Detail[] | null)?.[0] ?? null;
}

/** Where a posting link leads, for the button on a job page. */
export function siteOf(link: string) {
  const host = (() => { try { return new URL(link).hostname; } catch { return ""; } })();
  if (host.includes("linkedin")) return "LinkedIn";
  if (host.includes("naukri")) return "Naukri";
  return "the company's site";
}

/** When a role appeared: the posting date when the source gave one, else the day we found it. */
export const when = (r: Role) => r.posted_at ?? r.first_seen_at;

export function useData() {
  const [state, set] = useState<{ roles: Role[]; companies: Company[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { load().then(set, (e) => setError(String(e.message ?? e))); }, []);
  return { ...state, error, loading: !state && !error };
}

export async function vote(role: number, how: "good" | "not_for_us") {
  const { error } = await sb.rpc("sl_vote", { role, how });
  if (error) throw new Error(error.message);
}

export function ago(iso: string) {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 30) return `${days} days ago`;
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export function years(r: Role) {
  const [a, b] = [r.experience_min, r.experience_max];
  if (a == null && b == null) return null;
  if (a != null && b != null && a !== b) return `${a}–${b} years`;
  return `${a ?? b}${a != null && b == null ? "+" : ""} years`;
}
