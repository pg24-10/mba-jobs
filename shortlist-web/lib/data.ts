"use client";
// Everything the site reads comes from Supabase with the public key, which can see
// only roles that passed the check and only the columns granted in 014_shortlist.sql.
import { createClient } from "@supabase/supabase-js";
import { useEffect, useState, useSyncExternalStore } from "react";

const sb = createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!.replace(/\/rest\/v1\/?$/, "").replace(/\/$/, ""), process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!, {
  auth: { persistSession: false, autoRefreshToken: false },
});

type Row = {
  id: number; company_id: number; company: string; title: string; location_city: string | null;
  work_mode: string | null; links: string[]; posted_at: string | null; first_seen_at: string;
  experience_min: number | null; experience_max: number | null; role_type: string; summary: string | null;
};
/** One city a role is offered in, with that city's own posting. */
export type Place = { id: number; city: string | null; work_mode: string | null; links: string[] };
/** A listing: one role at one company, in every city it is offered in. */
export type Role = Row & { places: Place[] };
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

type Data = { roles: Role[]; companies: Company[] };
let cache: Promise<Data> | null = null;
let ready: Data | null = null;          // kept so a page you come back to draws at once, at full height
function load() {
  cache ??= Promise.all([all<Row>("sl_roles", COLS, "id"), all<Company>("sl_companies", "id,name,company_key,sector", "id")])
    .then(([rows, companies]) => (ready = { roles: mix(combine(rows)), companies }));
  cache.catch(() => { cache = null; });
  return cache;
}

/** The same role posted once per city becomes one listing with every city on it. */
function combine(rows: Row[]): Role[] {
  const groups = new Map<string, Row[]>();
  for (const r of rows) {
    const key = `${r.company_id}|${r.title.toLowerCase().replace(/\s+/g, " ").trim()}`;
    groups.set(key, [...(groups.get(key) ?? []), r]);
  }
  return [...groups.values()].map((g) => {
    g.sort((a, b) => place(a).localeCompare(place(b)) || a.id - b.id);
    const lead = g.find((r) => r.summary) ?? g[0];
    const stated = g.find((r) => r.experience_min != null || r.experience_max != null) ?? lead;
    return {
      ...lead,
      experience_min: stated.experience_min, experience_max: stated.experience_max,
      posted_at: g.map(when).sort().at(-1)!,
      places: g.map((r) => ({ id: r.id, city: r.location_city, work_mode: r.work_mode, links: r.links })),
    };
  });
}

export const place = (r: { location_city?: string | null; city?: string | null; work_mode: string | null }) =>
  r.location_city ?? r.city ?? (r.work_mode === "remote" ? "Remote" : "India");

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
export async function detail(role: Role): Promise<Detail | null> {
  const got = await Promise.all(role.places.map(async (p) => {
    const { data, error } = await sb.rpc("sl_role_detail", { role: p.id });
    if (error) throw new Error(error.message);
    return (data as Detail[] | null)?.[0] ?? null;
  }));
  return got.find((d) => d?.duties.length) ?? got.find(Boolean) ?? null;   // any city's write-up will do
}

/** Where a posting link leads, for the button on a job page. */
export function siteOf(link: string) {
  const host = (() => { try { return new URL(link).hostname; } catch { return ""; } })();
  if (host.includes("linkedin")) return "LinkedIn";
  if (host.includes("naukri")) return "Naukri";
  if (host.includes("indeed")) return "Indeed";
  if (host.includes("iimjobs")) return "iimjobs";
  return "the company's site";
}

/** When a role appeared: the posting date when the source gave one, else the day we found it. */
export const when = (r: Row) => r.posted_at ?? r.first_seen_at;

/** New means it appeared in the last three days. */
export const isNew = (r: Row) => Date.now() - new Date(when(r)).getTime() < 3 * 86400000;

// Saved roles are kept in this browser only: a list of role ids, no account.
const SAVED = "sl:saved";
const none = new Set<number>();
let savedRaw: string | null = null, savedSet = none;
const watchers = new Set<() => void>();
function readSaved() {
  let raw: string | null = null;
  try { raw = localStorage.getItem(SAVED); } catch {}
  if (raw !== savedRaw) {
    savedRaw = raw;
    try { savedSet = new Set((JSON.parse(raw ?? "[]") as unknown[]).filter((x): x is number => typeof x === "number")); } catch { savedSet = none; }
  }
  return savedSet;
}
function watch(fn: () => void) {
  watchers.add(fn); window.addEventListener("storage", fn);
  return () => { watchers.delete(fn); window.removeEventListener("storage", fn); };
}
/** The saved ids, and a way to save or drop a role. A role counts as saved in any of its cities. */
export function useSaved() {
  const ids = useSyncExternalStore(watch, readSaved, () => none);
  const has = (r: Role) => r.places.some((p) => ids.has(p.id));
  const toggle = (r: Role) => {
    const next = new Set(readSaved());
    if (has(r)) for (const p of r.places) next.delete(p.id); else next.add(r.id);
    try { localStorage.setItem(SAVED, JSON.stringify([...next])); } catch {}
    watchers.forEach((fn) => fn());
  };
  return { ids, has, toggle };
}

export function useData() {
  const [state, set] = useState<Data | null>(ready);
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

/** "I have this much experience": a role fits when its range reaches into the band.
 *  A role that only gives a minimum ("5+ years") is read as that and the three years above. */
export const BANDS: Record<string, [string, number, number]> = {
  "0-2": ["Under 2 years", 0, 2], "2-4": ["2–4 years", 2, 4], "4-6": ["4–6 years", 4, 6], "6+": ["6+ years", 6, 99],
};
export function fits(r: Role, band: string) {
  const b = BANDS[band];
  if (!b) return true;
  if (r.experience_min == null && r.experience_max == null) return false;
  const low = r.experience_min ?? 0, high = r.experience_max ?? low + 3;
  return low < b[2] && high >= b[1];
}
