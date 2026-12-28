"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, useEffect, useMemo, useRef } from "react";
import { BANDS, ROLE_TYPES, SECTORS, byCompany, byNewest, fits, isNew, place, unstated, useApplied, useSaved, useSeen, years, type Company, type Role } from "@/lib/data";

/** "Mumbai", "Delhi NCR · Mumbai · Pune", or the first three and how many more. */
export function where(r: Role, most = 3) {
  const names = [...new Set(r.places.map(place))];
  return names.length <= most ? names.join(" · ") : `${names.slice(0, most).join(" · ")} +${names.length - most} more`;
}
const mode = (r: Role) => (r.places.length === 1 && r.location_city && r.work_mode && r.work_mode !== "onsite" ? ` · ${r.work_mode}` : "");

/** The list remembers where you were when you open a role, so "back" returns you there. */
const LIST = "sl:list", FROM = "sl:from";
/** The home page showing one company's roles. */
export const rolesAt = (company: string) => `/?company=${encodeURIComponent(company)}`;
const SORTS: Record<string, string> = { "": "Mixed", new: "Newest", az: "Company A–Z" };

/** The star that keeps a role in this browser's saved list. */
export function Star({ r, label = false }: { r: Role; label?: boolean | "short" }) {
  const { has, toggle } = useSaved();
  const on = has(r);
  return (
    <button type="button" className={`star${on ? " on" : ""}${label ? " wide" : ""}`} aria-pressed={on}
      title={on ? "Remove from saved" : "Save this role"} aria-label={on ? "Remove from saved" : "Save this role"}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); toggle(r); }}>
      {on ? "★" : "☆"}{label && (on ? " Saved" : label === "short" ? " Save" : " Save this role")}
    </button>
  );
}

export function RoleRow({ r, sector, more = true, noYears = false }: { r: Role; sector?: string; more?: boolean; noYears?: boolean }) {
  const router = useRouter();
  const opened = useSeen().has(r), applied = useApplied().has(r);
  return (
    <Link className={`row${opened ? " seen" : ""}`} href={`/roles/${r.id}`} onClick={() => { try { sessionStorage.setItem(FROM, more ? String(r.id) : ""); } catch {} }}>
      <div className="co">
        <button type="button" className="colink" title={`All open roles at ${r.company}`}
          onClick={(e) => { e.preventDefault(); e.stopPropagation(); router.push(rolesAt(r.company)); }}>{r.company}</button>
        {sector && <small>{SECTORS[sector] ?? ""}</small>}
      </div>
      <div>
        <h3>{r.title}{isNew(r) && <span className="new">New</span>}{applied && <span className="new done">Applied</span>}</h3>
        {r.summary && <p>{r.summary}</p>}
      </div>
      <div className="facts">
        {where(r)}{mode(r)}
        <br />{years(r) ?? (noYears ? "Experience not stated" : null)}
        {more && <><br /><em>Read more</em><Star r={r} /></>}
      </div>
    </Link>
  );
}

export function RoleList({ roles, companies }: { roles: Role[]; companies: Company[] }) {
  // The filters live in the address, so they survive "back", a reload and a shared link.
  const sp = useSearchParams();
  const type = sp.get("type") ?? "", city = sp.get("city") ?? "", q = sp.get("q") ?? "", exp = sp.get("exp") ?? "";
  const sector = sp.get("sector") ?? "", company = sp.get("company") ?? "", sort = sp.get("sort") ?? "";
  // With an experience band chosen, roles that state no experience stay, after the ones that fit. "stated=1" hides them.
  const band = exp in BANDS, strict = band && sp.get("stated") === "1";
  const fresh = sp.get("new") === "1", kept = sp.get("saved") === "1", done = sp.get("applied") === "1";
  const { ids } = useSaved();
  const { ids: appliedIds } = useApplied();
  const shown = Math.max(50, Number(sp.get("n")) || 50);
  const set = (patch: Record<string, string>) => {
    const p = new URLSearchParams(sp.toString());
    if (!("n" in patch)) p.delete("n");
    for (const [k, v] of Object.entries(patch)) if (v) p.set(k, v); else p.delete(k);
    const s = p.toString();
    window.history.replaceState(null, "", s ? `?${s}` : window.location.pathname);
  };
  useEffect(() => { try { sessionStorage.setItem(LIST, sp.toString()); } catch {} }, [sp]);

  // On a phone the types are one strip that scrolls sideways; keep the chosen one in view.
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = strip.current, on = box?.querySelector<HTMLElement>("button.on");
    if (box && on && box.scrollWidth > box.clientWidth) box.scrollTo({ left: on.offsetLeft - (box.clientWidth - on.offsetWidth) / 2 });
  }, [type]);

  const sectorOf = useMemo(() => new Map(companies.map((c) => [c.id, c.sector])), [companies]);
  const cities = useMemo(() => [...new Set(roles.flatMap((r) => r.places.map((p) => p.city)).filter(Boolean) as string[])].sort(), [roles]);
  const sectors = useMemo(() => [...new Set(roles.map((r) => sectorOf.get(r.company_id) ?? ""))].filter((k) => SECTORS[k])
    .sort((a, b) => SECTORS[a].localeCompare(SECTORS[b])), [roles, sectorOf]);
  const text = useMemo(() => new Map(roles.map((r) =>
    [r.id, `${r.title} ${r.company} ${r.summary ?? ""} ${r.places.map(place).join(" ")}`.toLowerCase()])), [roles]);
  const ordered = useMemo(() => (sort === "new" ? [...roles].sort(byNewest) : sort === "az" ? [...roles].sort(byCompany) : roles), [roles, sort]);

  // Everything but the type, so each tab's number is what you would see on choosing it.
  const wide = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return ordered.filter((r) => (!city || r.places.some((p) => p.city === city)) && (fits(r, exp) || (band && unstated(r)))
      && (!sector || sectorOf.get(r.company_id) === sector) && (!company || r.company === company)
      && (!fresh || isNew(r)) && (!kept || r.places.some((p) => ids.has(p.id))) && (!done || r.places.some((p) => appliedIds.has(p.id)))
      && words.every((w) => text.get(r.id)!.includes(w)));
  }, [ordered, text, sectorOf, city, q, exp, band, sector, company, fresh, kept, done, ids, appliedIds]);
  const pool = useMemo(() => (strict ? wide.filter((r) => !unstated(r)) : wide), [wide, strict]);
  const savedOpen = useMemo(() => roles.filter((r) => r.places.some((p) => ids.has(p.id))).length, [roles, ids]);
  const appliedOpen = useMemo(() => roles.filter((r) => r.places.some((p) => appliedIds.has(p.id))).length, [roles, appliedIds]);
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of pool) m.set(r.role_type, (m.get(r.role_type) ?? 0) + 1);
    return m;
  }, [pool]);
  const ofType = useMemo(() => (type ? wide.filter((r) => r.role_type === type) : wide), [wide, type]);
  const loose = useMemo(() => (band ? ofType.filter(unstated) : []), [ofType, band]);
  const stated = band ? ofType.length - loose.length : ofType.length;
  // The ones that fit first, in the order chosen; then the ones that do not say.
  const list = useMemo(() => (!band ? ofType : [...ofType.filter((r) => !unstated(r)), ...(strict ? [] : loose)]), [ofType, loose, band, strict]);
  const n = (x: number) => x.toLocaleString("en-IN");

  // The opening: the newest few, no more than two from one company, then everything.
  const news = useMemo(() => roles.filter(isNew).sort(byNewest), [roles]);
  const lead = useMemo(() => {
    const per = new Map<number, number>(), out: Role[] = [];
    for (const r of news) {
      const n = per.get(r.company_id) ?? 0;
      if (n >= 2) continue;
      per.set(r.company_id, n + 1);
      if (out.push(r) === 8) break;
    }
    return out;
  }, [news]);
  const filtered = !!(type || city || q || exp || sector || company || fresh || kept || done);
  const opening = !filtered && !sort && lead.length > 0 && news.length < roles.length;
  const empty = kept && !savedOpen ? "Nothing saved yet. Tap the ☆ on a role to keep it here. Saved roles stay in this browser."
    : done && !appliedOpen ? "Nothing marked as applied yet. Use “Mark as applied” on a role’s page. The marks stay in this browser." : "No roles match.";

  return (
    <>
      <div className="types" ref={strip}>
        <button className={type ? "" : "on"} aria-pressed={!type} onClick={() => set({ type: "" })}>All roles<sup>{pool.length.toLocaleString("en-IN")}</sup></button>
        {Object.entries(ROLE_TYPES).filter(([k]) => counts.get(k) || type === k).map(([k, label]) => (
          <button key={k} className={type === k ? "on" : ""} aria-pressed={type === k} onClick={() => set({ type: k })}>{label}<sup>{(counts.get(k) ?? 0).toLocaleString("en-IN")}</sup></button>
        ))}
      </div>
      <div className="tools">
        <input type="search" placeholder="Search a title, company or keyword" aria-label="Search roles" value={q} onChange={(e) => set({ q: e.target.value })} />
        <select value={city} onChange={(e) => set({ city: e.target.value })} aria-label="City">
          <option value="">All cities</option>
          {cities.map((c) => <option key={c}>{c}</option>)}
        </select>
        <select value={sector} onChange={(e) => set({ sector: e.target.value })} aria-label="Sector">
          <option value="">All sectors</option>
          {sectors.map((k) => <option key={k} value={k}>{SECTORS[k]}</option>)}
        </select>
        <select value={exp} onChange={(e) => set(e.target.value ? { exp: e.target.value } : { exp: "", stated: "" })} aria-label="Your experience">
          <option value="">Any experience</option>
          {Object.entries(BANDS).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}
        </select>
        <span className="count">{band && loose.length ? `${n(stated)} match · ${n(loose.length)} not stated${strict ? " (hidden)" : ""}` : `${n(list.length)} roles`}</span>
      </div>
      <div className="picks">
        <button className={fresh ? "on" : ""} aria-pressed={fresh} onClick={() => set({ new: fresh ? "" : "1" })}>New this week</button>
        <button className={kept ? "on" : ""} aria-pressed={kept} onClick={() => set({ saved: kept ? "" : "1" })}>★ Saved{savedOpen ? ` (${savedOpen})` : ""}</button>
        <button className={done ? "on" : ""} aria-pressed={done} onClick={() => set({ applied: done ? "" : "1" })}>Applied{appliedOpen ? ` (${appliedOpen})` : ""}</button>
        {filtered && (
          <button className="clear" onClick={() => set({ type: "", city: "", q: "", exp: "", stated: "", sector: "", company: "", new: "", saved: "", applied: "" })}>Clear filters</button>
        )}
        <label className="sort">Sort
          <select value={sort in SORTS ? sort : ""} onChange={(e) => set({ sort: e.target.value })}>
            {Object.entries(SORTS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </label>
      </div>
      {company && (
        <button className="chip" onClick={() => set({ company: "" })} aria-label={`Roles at ${company}. Remove this filter`}>
          Roles at <b>{company}</b> <span aria-hidden="true">✕</span>
        </button>
      )}
      {band && loose.length > 0 && (
        <p className="unsaid">
          {n(stated)} fit your experience. {n(loose.length)} more do not state any{strict ? " and are hidden. " : "; they come after. "}
          <button className="textbtn" onClick={() => set({ stated: strict ? "" : "1" })}>{strict ? "Show them" : "Hide them"}</button>
        </p>
      )}
      {opening && (
        <>
          <div className="lead"><h2>New this week</h2><button onClick={() => set({ new: "1" })}>See all {news.length.toLocaleString("en-IN")} new</button></div>
          {lead.map((r) => <RoleRow key={r.id} r={r} sector={sectorOf.get(r.company_id)} />)}
          <div className="lead all"><h2>All roles</h2></div>
        </>
      )}
      {list.slice(0, shown).map((r, i) => (
        <Fragment key={r.id}>
          {band && !strict && i === stated && (
            <div className="lead all loose"><h2>Experience not stated · {n(loose.length)}</h2><button onClick={() => set({ stated: "1" })}>Hide these</button></div>
          )}
          <RoleRow r={r} sector={sectorOf.get(r.company_id)} noYears={band} />
        </Fragment>
      ))}
      {!list.length && !(strict && loose.length) && <p className="note">{empty}</p>}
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
