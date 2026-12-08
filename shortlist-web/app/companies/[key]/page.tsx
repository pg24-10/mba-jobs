"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { SECTORS, useData } from "@/lib/data";
import { RoleList } from "../../roles";

export default function CompanyPage() {
  const key = decodeURIComponent(String(useParams().key ?? ""));
  const { roles, companies, error, loading } = useData();
  const company = companies?.find((c) => c.company_key === key);
  const mine = roles?.filter((r) => r.company_id === company?.id) ?? [];
  return (
    <>
      <Link className="back" href="/companies">← All companies</Link>
      {loading && <p className="note">Loading…</p>}
      {error && <p className="note">Could not load: {error}</p>}
      {companies && !company && <p className="note">This company is not on the list.</p>}
      {company && (
        <>
          <div className="kicker">{SECTORS[company.sector] ?? ""}</div>
          <h1>{company.name}</h1>
          {mine.length
            ? <RoleList roles={mine} companies={companies!} />
            : <p className="note">No open roles that pass the check right now.</p>}
        </>
      )}
    </>
  );
}
