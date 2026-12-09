"use client";
import { useData } from "@/lib/data";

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
