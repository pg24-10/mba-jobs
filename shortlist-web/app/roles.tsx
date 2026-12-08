"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { ROLE_TYPES, ago, vote, when, years, type Company, type Role } from "@/lib/data";

const PERIODS: [string, number][] = [["This week", 7], ["Last 30 days", 30], ["All open roles", 0]];

export function RoleList({ roles, companies, withPeriod = true }: { roles: Role[]; companies: Company[]; withPeriod?: boolean }) {
  const [type, setType] = useState("");
  const [city, setCity] = useState("");
  const [days, setDays] = useState(withPeriod ? 7 : 0);
  const [q, setQ] = useState("");
  const [shown, setShown] = useState(50);
  const [hidden, setHidden] = useState<Set<number>>(new Set());
  const [now] = useState(() => Date.now());
  const keyOf = useMemo(() => new Map(companies.map((c) => [c.id, c.company_key])), [companies]);
  const cities = useMemo(() => [...new Set(roles.map((r) => r.location_city).filter(Boolean) as string[])].sort(), [roles]);

  const list = useMemo(() => {
    const since = days ? now - days * 86400000 : 0;
    const needle = q.trim().toLowerCase();
    return roles.filter((r) =>
      !hidden.has(r.id) && (!type || r.role_type === type) && (!city || r.location_city === city)
      && (!since || new Date(when(r)).getTime() >= since)
      && (!needle || `${r.title} ${r.company}`.toLowerCase().includes(needle)));
  }, [roles, type, city, days, q, hidden, now]);

  function notForUs(id: number) {
    setHidden((h) => new Set(h).add(id));
    vote(id, "not_for_us").catch(() => {});
  }

  return (
    <>
      <div className="filters">
        {withPeriod && (
          <select value={days} onChange={(e) => { setDays(+e.target.value); setShown(50); }} aria-label="Period">
            {PERIODS.map(([label, d]) => <option key={d} value={d}>{label}</option>)}
          </select>
        )}
        <select value={type} onChange={(e) => { setType(e.target.value); setShown(50); }} aria-label="Role type">
          <option value="">All role types</option>
          {Object.entries(ROLE_TYPES).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
        <select value={city} onChange={(e) => { setCity(e.target.value); setShown(50); }} aria-label="City">
          <option value="">All cities</option>
          {cities.map((c) => <option key={c}>{c}</option>)}
        </select>
        <input type="search" placeholder="Search title or company" value={q} onChange={(e) => { setQ(e.target.value); setShown(50); }} />
      </div>
      <p className="sub">{list.length.toLocaleString("en-IN")} roles</p>
      {list.slice(0, shown).map((r) => (
        <article className="role" key={r.id}>
          <h2>{r.title}</h2>
          <div className="meta">
            <Link className="co" href={`/companies/${encodeURIComponent(keyOf.get(r.company_id) ?? "")}`}>{r.company}</Link>
            <span>{r.location_city ?? (r.work_mode === "remote" ? "Remote" : "India")}</span>
            {years(r) && <span>{years(r)}</span>}
            <span>{ago(when(r))}</span>
            <span className="tag">{ROLE_TYPES[r.role_type] ?? r.role_type}</span>
          </div>
          {r.summary && <p>{r.summary}</p>}
          <div className="actions">
            {r.links[0] && <a className="btn primary" href={r.links[0]} target="_blank" rel="noopener noreferrer">Open posting</a>}
            <button className="btn" onClick={() => notForUs(r.id)}>Not for us</button>
          </div>
        </article>
      ))}
      {!list.length && <p className="note">No roles match these filters.</p>}
      {list.length > shown && <button className="btn more" onClick={() => setShown(shown + 50)}>Show more</button>}
    </>
  );
}
