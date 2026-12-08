"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useData } from "@/lib/data";

export function Pages() {
  const path = usePathname();
  const onCompanies = path.startsWith("/companies");
  return (
    <nav className="pages">
      <Link href="/" className={onCompanies ? "" : "on"}>Roles</Link>
      <Link href="/companies" className={onCompanies ? "on" : ""}>Companies</Link>
    </nav>
  );
}

export function Dateline() {
  const { roles } = useData();
  const companies = new Set(roles?.map((r) => r.company_id)).size;
  return (
    <div className="dateline">
      <span>{roles ? `${roles.length.toLocaleString("en-IN")} open roles at ${companies} companies` : ""}</span>
      <span>Updated daily</span>
    </div>
  );
}
