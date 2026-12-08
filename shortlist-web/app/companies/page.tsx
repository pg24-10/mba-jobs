"use client";
import Link from "next/link";
import { useMemo } from "react";
import { SECTORS, useData } from "@/lib/data";

export default function Companies() {
  const { roles, companies, error, loading } = useData();
  const counts = useMemo(() => {
    const m = new Map<number, number>();
    for (const r of roles ?? []) m.set(r.company_id, (m.get(r.company_id) ?? 0) + 1);
    return m;
  }, [roles]);
  return (
    <>
      <div className="pagehead">
        <h1>Companies</h1>
        <p className="serif">{companies ? `${companies.length} companies followed, ${counts.size} with an open role right now.` : " "}</p>
      </div>
      {loading && <p className="note">Loading companies…</p>}
      {error && <p className="note">Could not load companies: {error}</p>}
      {companies && Object.entries(SECTORS).map(([code, label]) => {
        const list = companies.filter((c) => c.sector === code)
          .sort((a, b) => (counts.get(b.id) ?? 0) - (counts.get(a.id) ?? 0) || a.name.localeCompare(b.name));
        if (!list.length) return null;
        return (
          <section key={code}>
            <h2 className="sector">{label}</h2>
            <div className="grid">
              {list.map((c) => (
                <Link key={c.id} href={`/companies/${encodeURIComponent(c.company_key)}`} className={`cocard${counts.get(c.id) ? "" : " none"}`}>
                  <span>{c.name}</span>
                  <span className="n">{counts.get(c.id) ?? "–"}</span>
                </Link>
              ))}
            </div>
          </section>
        );
      })}
    </>
  );
}
