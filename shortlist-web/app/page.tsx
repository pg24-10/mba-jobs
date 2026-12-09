"use client";
import { Suspense } from "react";
import { useData } from "@/lib/data";
import { RoleList } from "./roles";

export default function Page() {
  const { roles, companies, error, loading } = useData();
  return (
    <>
      {loading && <p className="note">Loading roles…</p>}
      {error && <p className="note">Could not load roles: {error}</p>}
      {roles && companies && <Suspense><RoleList roles={roles} companies={companies} /></Suspense>}
    </>
  );
}
