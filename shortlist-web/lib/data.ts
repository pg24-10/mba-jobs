"use client";
// Everything the site reads comes from Supabase with the public key, which can see
// only roles that passed the check and only the columns granted in 014_shortlist.sql.
import { createClient } from "@supabase/supabase-js";
import { useEffect, useSyncExternalStore } from "react";
import { COLS, COMPANY_COLS, supabaseUrl, tidy } from "./shared";
export { tidy };

const sb = createClient(supabaseUrl(), process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!, {
  auth: { persistSession: false, autoRefreshToken: false },
});

type Row = {
  id: number; company_id: number; company: string; title: string; location_city: string | null;
  work_mode: string | null; links: string[]; posted_at: string | null; first_seen_at: string; listed_at: string;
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

// The list is read from the site's own cached copy (app/api/list). If that fails, straight from
// the database; if that fails too, twice more after a pause; and if nothing comes, the copy this
// browser kept from its last visit. A visitor never sees the database's own error text.
type Raw = { rows: Row[]; companies: Company[] };
type Data = { roles: Role[]; companies: Company[]; asOf?: number };   // asOf: shown from the kept copy of that moment
const KEPT = "sl:list:kept";
const okShape = (x: unknown): x is Raw => {
  const r = x as Raw | null;
  return !!r && Array.isArray(r.rows) && Array.isArray(r.companies) && r.rows.length > 0
    && typeof r.rows[0]?.id === "number" && typeof r.rows[0]?.title === "string" && Array.isArray(r.rows[0]?.links);
};

async function fromSite(): Promise<Raw> {
  const res = await fetch("/api/list");
  if (!res.ok) throw new Error(`list route answered ${res.status}`);
  const got: unknown = await res.json();
  if (!okShape(got)) throw new Error("list route returned an unexpected shape");
  return { rows: got.rows, companies: got.companies };
}
/** Straight from the database, four pages of 1,000 at a time. */
async function all<T>(table: string, cols: string): Promise<T[]> {
  const out: T[] = [];
  for (let from = 0; ; from += 4000) {
    const pages = await Promise.all([0, 1, 2, 3].map(async (i) => {
      const { data, error } = await sb.from(table).select(cols).order("id", { ascending: false }).range(from + i * 1000, from + i * 1000 + 999);
      if (error) throw new Error(error.message);
      return (data ?? []) as unknown as T[];
    }));
    out.push(...pages.flat());
    if (pages[3].length < 1000) return out;
  }
}
async function fromDb(): Promise<Raw> {
  const [rows, companies] = await Promise.all([all<Row>("sl_roles", COLS), all<Company>("sl_companies", COMPANY_COLS)]);
  if (!okShape({ rows, companies })) throw new Error("database returned no roles");
  return { rows, companies };
}
async function fetchList(): Promise<Raw> {
  for (let tries = 0; ; tries++) {
    try {
      try { return await fromSite(); } catch (e) { console.error("Shortlist: cached list failed, reading the database.", e); }
      return await fromDb();
    } catch (e) {
      console.error("Shortlist: could not load the list.", e);
      if (tries >= 2) throw e;
      await new Promise((go) => setTimeout(go, 700 * (tries + 1)));
    }
  }
}
function build({ rows, companies }: Raw): Data {
  const once = [...new Map(rows.map((r) => [r.id, r])).values()];
  return { roles: mix(combine(once)), companies };
}
function keep(raw: Raw) {   // about 1 MB; if the browser has no room, go without
  try { localStorage.setItem(KEPT, JSON.stringify({ ...raw, at: Date.now() })); } catch {}
}
function kept(): Data | null {
  try {
    const old = JSON.parse(localStorage.getItem(KEPT) ?? "null") as (Raw & { at?: number }) | null;
    return okShape(old) ? { ...build(old), asOf: typeof old.at === "number" ? old.at : 0 } : null;
  } catch { return null; }
}

type State = { data: Data | null; failed: boolean };
const EMPTY: State = { data: null, failed: false };
let state = EMPTY, busy = false;         // kept so a page you come back to draws at once, at full height
const subs = new Set<() => void>();
const put = (s: State) => { state = s; subs.forEach((fn) => fn()); };
const sub = (fn: () => void) => { subs.add(fn); return () => { subs.delete(fn); }; };
/** Loads the list once. Called again it retries, but only if the last try failed or fell back to the kept copy. */
function load() {
  if (busy || (state.data && state.data.asOf == null)) return;
  busy = true;
  if (!state.data && state.failed) put(EMPTY);
  fetchList().then(
    (raw) => { put({ data: build(raw), failed: false }); keep(raw); },
    () => { if (!state.data) { const old = kept(); put(old ? { data: old, failed: false } : { data: null, failed: true }); } },
  ).catch((e) => { console.error("Shortlist: could not draw the list.", e); if (!state.data) put({ data: null, failed: true }); })
    .finally(() => { busy = false; });
}

/** The same role posted once per city becomes one listing with every city on it. */
function combine(rows: Row[]): Role[] {
  const groups = new Map<string, Row[]>();
  for (const r of rows) {
    const key = `${r.company_id}|${tidy(r.title, [r.location_city]).toLowerCase()}`;
    groups.set(key, [...(groups.get(key) ?? []), r]);
  }
  return [...groups.values()].map((g) => {
    g.sort((a, b) => place(a).localeCompare(place(b)) || a.id - b.id);
    const lead = g.find((r) => r.summary) ?? g[0];
    const stated = g.find((r) => r.experience_min != null || r.experience_max != null) ?? lead;
    return {
      ...lead,
      title: tidy(lead.title, g.map((r) => r.location_city)),
      listed_at: g.map(listed).sort()[0],          // new only if the role is new in every city
      experience_min: stated.experience_min, experience_max: stated.experience_max,
      posted_at: g.map(when).sort().at(-1)!,
      places: g.map((r) => ({ id: r.id, city: r.location_city, work_mode: r.work_mode, links: r.links })),
    };
  });
}

export const place = (r: { location_city?: string | null; city?: string | null; work_mode: string | null }) =>
  r.location_city ?? r.city ?? (r.work_mode === "remote" ? "Remote" : "India");

/** Companies take turns, A to Z, so one large employer never fills the page: every company's
 *  first role (by title), then every company's second, and so on. The company that goes first
 *  moves on each day, so the top of the list is not the same every visit. */
function mix(roles: Role[]) {
  const sorted = [...roles].sort(byCompany);
  const order = [...new Set(sorted.map((r) => r.company_id))];
  const now = new Date(), day = Math.floor((now.getTime() - new Date(now.getFullYear(), 0, 0).getTime()) / 86400000);
  const start = order.length ? (day * 53) % order.length : 0;
  const rank = new Map(order.map((id, i) => [id, (i - start + order.length) % order.length]));
  const turn = new Map<number, number>(), seen = new Map<number, number>();
  for (const r of sorted) { const n = seen.get(r.company_id) ?? 0; turn.set(r.id, n); seen.set(r.company_id, n + 1); }
  return sorted.sort((a, b) => turn.get(a.id)! - turn.get(b.id)! || rank.get(a.company_id)! - rank.get(b.company_id)!);
}
export const byCompany = (a: Role, b: Role) => a.company.localeCompare(b.company) || a.title.localeCompare(b.title) || a.id - b.id;
export const byNewest = (a: Role, b: Role) => listed(b).localeCompare(listed(a)) || byCompany(a, b);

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

/** When a role first appeared on Shortlist. */
export const listed = (r: Row) => r.listed_at ?? r.first_seen_at;

/** New means new to Shortlist: listed in the last seven days, whatever the posting's own date. */
export const isNew = (r: Row) => Date.now() - new Date(listed(r)).getTime() < 7 * 86400000;

// Saved, applied and opened roles are kept in this browser only: lists of role ids, no account.
// Where the browser gives no storage (private mode), the marks last until the tab is closed.
const none = new Set<number>();
const watchers = new Set<() => void>();
function watch(fn: () => void) {
  watchers.add(fn); window.addEventListener("storage", fn);
  return () => { watchers.delete(fn); window.removeEventListener("storage", fn); };
}
function marks(key: string) {
  let raw: string | null = null, set = none, mem: Set<number> | null = null;
  const read = () => {
    if (mem) return mem;
    let now: string | null = null;
    try { now = localStorage.getItem(key); } catch {}
    if (now !== raw) {
      raw = now;
      try { set = new Set((JSON.parse(raw ?? "[]") as unknown[]).filter((x): x is number => typeof x === "number")); } catch { set = none; }
    }
    return set;
  };
  const write = (next: Set<number>) => {
    try { localStorage.setItem(key, JSON.stringify([...next].slice(-3000))); mem = null; } catch { mem = next; }
    watchers.forEach((fn) => fn());
  };
  return { read, write };
}
const SAVED = marks("sl:saved"), APPLIED = marks("sl:applied"), SEEN = marks("sl:seen");
/** The marked ids, and a way to mark or unmark a role. A role counts as marked in any of its cities. */
function useMarks(m: ReturnType<typeof marks>) {
  const ids = useSyncExternalStore(watch, m.read, () => none);
  const has = (r: Role) => r.places.some((p) => ids.has(p.id));
  const toggle = (r: Role) => {
    const next = new Set(m.read());
    if (has(r)) for (const p of r.places) next.delete(p.id); else next.add(r.id);
    m.write(next);
  };
  return { ids, has, toggle };
}
/** Remembers that this role's page was opened here. */
export const markSeen = (r: Role) => { if (!r.places.some((p) => SEEN.read().has(p.id))) SEEN.write(new Set([...SEEN.read(), r.id])); };
export const useSaved = () => useMarks(SAVED);
export const useApplied = () => useMarks(APPLIED);
/** Roles whose page has been opened in this browser. */
export const useSeen = () => useMarks(SEEN);

export function useData() {
  const s = useSyncExternalStore(sub, () => state, () => EMPTY);
  useEffect(load, []);
  return { roles: s.data?.roles, companies: s.data?.companies, asOf: s.data?.asOf, failed: s.failed, loading: !s.data && !s.failed, retry: load };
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
  if (a === 0 && b == null) return "No experience needed";
  if (a != null && b != null && a !== b) return `${a}–${b} years`;
  return `${a ?? b}${a != null && b == null ? "+" : ""} years`;
}

/** "I have this much experience": a role fits when its range reaches into the band.
 *  A role that only gives a minimum ("5+ years") is read as that and the three years above. */
export const BANDS: Record<string, [string, number, number]> = {
  "0-2": ["Under 2 years", 0, 2], "2-4": ["2–4 years", 2, 4], "4-6": ["4–6 years", 4, 6], "6+": ["6+ years", 6, 99],
};
/** A role that names no experience at all. It is never dropped by an experience band: it is shown after the ones that fit. */
export const unstated = (r: Role) => r.experience_min == null && r.experience_max == null;
export function fits(r: Role, band: string) {
  const b = BANDS[band];
  if (!b) return true;
  if (r.experience_min == null && r.experience_max == null) return false;
  const low = r.experience_min ?? 0, high = r.experience_max ?? low + 3;
  return low < b[2] && high >= b[1];
}
