"use client";
import { Suspense } from "react";
import { useData } from "@/lib/data";
import { Failed, Skeleton } from "./chrome";
import { RoleList } from "./roles";

export default function Page() {
  const { roles, companies, failed, retry } = useData();
  if (failed) return <Failed retry={retry} />;
  if (!roles || !companies) return <Skeleton />;
  return <Suspense fallback={<Skeleton />}><RoleList roles={roles} companies={companies} /></Suspense>;
}
