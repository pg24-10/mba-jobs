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
      <p className="sub"><Link href="/companies">← All companies</Link></p>
      {loading && <p className="note">Loading…</p>}
      {error && <p className="note">Could not load: {error}</p>}
      {companies && !company && <p className="note">This company is not on the list.</p>}
      {company && (
        <>
          <h1>{company.name}</h1>
          <p className="sub">{SECTORS[company.sector] ?? ""}</p>
          {mine.length
            ? <RoleList roles={mine} companies={companies!} withPeriod={false} />
            : <p className="note">No open roles that pass the check right now.</p>}
        </>
      )}
    </>
  );
}
