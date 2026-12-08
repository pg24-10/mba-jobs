"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { ROLE_TYPES, SECTORS, years, type Company, type Role } from "@/lib/data";

export const place = (r: Role) => r.location_city ?? (r.work_mode === "remote" ? "Remote" : "India");

export function RoleRow({ r, sector, more = true }: { r: Role; sector?: string; more?: boolean }) {
  return (
    <Link className="row" href={`/roles/${r.id}`}>
      <div className="co">{r.company}{sector && <small>{SECTORS[sector] ?? ""}</small>}</div>
      <div><h3>{r.title}</h3>{r.summary && <p>{r.summary}</p>}</div>
      <div className="facts">
        {place(r)}{r.location_city && r.work_mode && r.work_mode !== "onsite" ? ` · ${r.work_mode}` : ""}
        <br />{years(r)}
        {more && <><br /><em>Read more</em></>}
      </div>
    </Link>
  );
}

export function RoleList({ roles, companies }: { roles: Role[]; companies: Company[] }) {
  const [type, setType] = useState("");
  const [city, setCity] = useState("");
  const [q, setQ] = useState("");
  const [shown, setShown] = useState(50);
  const sectorOf = useMemo(() => new Map(companies.map((c) => [c.id, c.sector])), [companies]);
  const cities = useMemo(() => [...new Set(roles.map((r) => r.location_city).filter(Boolean) as string[])].sort(), [roles]);
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of roles) m.set(r.role_type, (m.get(r.role_type) ?? 0) + 1);
    return m;
  }, [roles]);

  const list = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return roles.filter((r) => (!type || r.role_type === type) && (!city || r.location_city === city)
      && (!needle || `${r.title} ${r.company}`.toLowerCase().includes(needle)));
  }, [roles, type, city, q]);
  const pick = (t: string) => { setType(t); setShown(50); };

  return (
    <>
      <div className="types">
        <button className={type ? "" : "on"} onClick={() => pick("")}>All roles<sup>{roles.length.toLocaleString("en-IN")}</sup></button>
        {Object.entries(ROLE_TYPES).filter(([k]) => counts.get(k)).map(([k, label]) => (
          <button key={k} className={type === k ? "on" : ""} onClick={() => pick(k)}>{label}<sup>{counts.get(k)!.toLocaleString("en-IN")}</sup></button>
        ))}
      </div>
      <div className="tools">
        <input type="search" placeholder="Search a title or company" value={q} onChange={(e) => { setQ(e.target.value); setShown(50); }} />
        <select value={city} onChange={(e) => { setCity(e.target.value); setShown(50); }} aria-label="City">
          <option value="">All cities</option>
          {cities.map((c) => <option key={c}>{c}</option>)}
        </select>
        <span className="count">{list.length.toLocaleString("en-IN")} roles</span>
      </div>
      {list.slice(0, shown).map((r) => <RoleRow key={r.id} r={r} sector={sectorOf.get(r.company_id)} />)}
      {!list.length && <p className="note">No roles match.</p>}
      {list.length > shown && <button className="morebtn" onClick={() => setShown(shown + 50)}>Show more</button>}
    </>
  );
}
