"use client";
import { useData } from "@/lib/data";
import { RoleList } from "./roles";

export default function Page() {
  const { roles, companies, error, loading } = useData();
  return (
    <>
      <h1>Open roles</h1>
      <p className="sub">Roles at a chosen list of companies, kept only when they suit an MBA with a few years of experience.</p>
      {loading && <p className="note">Loading roles…</p>}
      {error && <p className="note">Could not load roles: {error}</p>}
      {roles && companies && <RoleList roles={roles} companies={companies} />}
    </>
  );
}
