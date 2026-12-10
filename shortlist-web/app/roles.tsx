"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo } from "react";
import { BANDS, ROLE_TYPES, SECTORS, fits, isNew, place, useSaved, years, type Company, type Role } from "@/lib/data";

/** "Mumbai", "Delhi NCR · Mumbai · Pune", or the first three and how many more. */
export function where(r: Role, most = 3) {
  const names = [...new Set(r.places.map(place))];
  return names.length <= most ? names.join(" · ") : `${names.slice(0, most).join(" · ")} +${names.length - most} more`;
}
const mode = (r: Role) => (r.places.length === 1 && r.location_city && r.work_mode && r.work_mode !== "onsite" ? ` · ${r.work_mode}` : "");

/** The list remembers where you were when you open a role, so "back" returns you there. */
const LIST = "sl:list", FROM = "sl:from";

/** The star that keeps a role in this browser's saved list. */
export function Star({ r, label = false }: { r: Role; label?: boolean }) {
  const { has, toggle } = useSaved();
  const on = has(r);
  return (
    <button type="button" className={`star${on ? " on" : ""}${label ? " wide" : ""}`} aria-pressed={on}
      title={on ? "Remove from saved" : "Save this role"} aria-label={on ? "Remove from saved" : "Save this role"}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); toggle(r); }}>
      {on ? "★" : "☆"}{label && (on ? " Saved" : " Save this role")}
    </button>
  );
}

export function RoleRow({ r, sector, more = true }: { r: Role; sector?: string; more?: boolean }) {
  return (
    <Link className="row" href={`/roles/${r.id}`} onClick={() => { try { sessionStorage.setItem(FROM, more ? String(r.id) : ""); } catch {} }}>
      <div className="co">{r.company}{sector && <small>{SECTORS[sector] ?? ""}</small>}</div>
      <div><h3>{r.title}{isNew(r) && <span className="new">New</span>}</h3>{r.summary && <p>{r.summary}</p>}</div>
      <div className="facts">
        {where(r)}{mode(r)}
        <br />{years(r)}
        {more && <><br /><em>Read more</em><Star r={r} /></>}
      </div>
    </Link>
  );
}

export function RoleList({ roles, companies }: { roles: Role[]; companies: Company[] }) {
  // The filters live in the address, so they survive "back", a reload and a shared link.
  const sp = useSearchParams();
  const type = sp.get("type") ?? "", city = sp.get("city") ?? "", q = sp.get("q") ?? "", exp = sp.get("exp") ?? "";
  const fresh = sp.get("new") === "1", kept = sp.get("saved") === "1";
  const { ids } = useSaved();
  const shown = Math.max(50, Number(sp.get("n")) || 50);
  const set = (patch: Record<string, string>) => {
    const p = new URLSearchParams(sp.toString());
    if (!("n" in patch)) p.delete("n");
    for (const [k, v] of Object.entries(patch)) if (v) p.set(k, v); else p.delete(k);
    const s = p.toString();
    window.history.replaceState(null, "", s ? `?${s}` : window.location.pathname);
  };
  useEffect(() => { try { sessionStorage.setItem(LIST, sp.toString()); } catch {} }, [sp]);

  const sectorOf = useMemo(() => new Map(companies.map((c) => [c.id, c.sector])), [companies]);
  const cities = useMemo(() => [...new Set(roles.flatMap((r) => r.places.map((p) => p.city)).filter(Boolean) as string[])].sort(), [roles]);
  const text = useMemo(() => new Map(roles.map((r) =>
    [r.id, `${r.title} ${r.company} ${r.summary ?? ""} ${r.places.map(place).join(" ")}`.toLowerCase()])), [roles]);

  // Everything but the type, so each tab's number is what you would see on choosing it.
  const pool = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return roles.filter((r) => (!city || r.places.some((p) => p.city === city)) && fits(r, exp)
      && (!fresh || isNew(r)) && (!kept || r.places.some((p) => ids.has(p.id)))
      && words.every((w) => text.get(r.id)!.includes(w)));
  }, [roles, text, city, q, exp, fresh, kept, ids]);
  const savedOpen = useMemo(() => roles.filter((r) => r.places.some((p) => ids.has(p.id))).length, [roles, ids]);
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of pool) m.set(r.role_type, (m.get(r.role_type) ?? 0) + 1);
    return m;
  }, [pool]);
  const list = useMemo(() => (type ? pool.filter((r) => r.role_type === type) : pool), [pool, type]);

  return (
    <>
      <div className="types">
        <button className={type ? "" : "on"} onClick={() => set({ type: "" })}>All roles<sup>{pool.length.toLocaleString("en-IN")}</sup></button>
        {Object.entries(ROLE_TYPES).filter(([k]) => counts.get(k) || type === k).map(([k, label]) => (
          <button key={k} className={type === k ? "on" : ""} onClick={() => set({ type: k })}>{label}<sup>{(counts.get(k) ?? 0).toLocaleString("en-IN")}</sup></button>
        ))}
      </div>
      <div className="tools">
        <input type="search" placeholder="Search a title, company or keyword" value={q} onChange={(e) => set({ q: e.target.value })} />
        <select value={city} onChange={(e) => set({ city: e.target.value })} aria-label="City">
          <option value="">All cities</option>
          {cities.map((c) => <option key={c}>{c}</option>)}
        </select>
        <select value={exp} onChange={(e) => set({ exp: e.target.value })} aria-label="Your experience">
          <option value="">Any experience</option>
          {Object.entries(BANDS).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}
        </select>
        <span className="count">{list.length.toLocaleString("en-IN")} roles</span>
      </div>
      <div className="picks">
        <button className={fresh ? "on" : ""} aria-pressed={fresh} onClick={() => set({ new: fresh ? "" : "1" })}>New in the last 3 days</button>
        <button className={kept ? "on" : ""} aria-pressed={kept} onClick={() => set({ saved: kept ? "" : "1" })}>★ Saved{savedOpen ? ` (${savedOpen})` : ""}</button>
        {(type || city || q || exp || fresh || kept) && (
          <button className="clear" onClick={() => set({ type: "", city: "", q: "", exp: "", new: "", saved: "" })}>Clear filters</button>
        )}
      </div>
      {list.slice(0, shown).map((r) => <RoleRow key={r.id} r={r} sector={sectorOf.get(r.company_id)} />)}
      {!list.length && <p className="note">{kept && !savedOpen ? "Nothing saved yet. Tap the ☆ on a role to keep it here. Saved roles stay in this browser." : "No roles match."}</p>}
      {list.length > shown && <button className="morebtn" onClick={() => set({ n: String(shown + 50) })}>Show more</button>}
    </>
  );
}

/** For the role page's "All roles" link: the list as you left it, and whether you came straight from it. */
export function lastList(id: number) {
  try {
    const s = sessionStorage.getItem(LIST) ?? "";
    return { href: s ? `/?${s}` : "/", cameFromList: sessionStorage.getItem(FROM) === String(id) };
  } catch { return { href: "/", cameFromList: false }; }
}
