"use client";
import { useData } from "@/lib/data";

export function Dateline() {
  const { roles, asOf } = useData();
  const companies = new Set(roles?.map((r) => r.company_id)).size;
  const then = asOf ? new Date(asOf).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "";
  return (
    <>
      <div className="dateline">
        <span>{roles ? `${roles.length.toLocaleString("en-IN")} open roles at ${companies} companies` : ""}</span>
        <span>Updated daily</span>
      </div>
      {asOf != null && <p className="stale" role="status">{then ? `Showing the list as of ${then}.` : "Showing the list from your last visit."} Could not refresh.</p>}
    </>
  );
}

/** Grey rows in the shape of the list, shown while it loads. */
export function Skeleton({ rows = 7 }: { rows?: number }) {
  return (
    <div className="skel" role="status" aria-label="Loading roles">
      <div className="bar" />
      {Array.from({ length: rows }, (_, i) => (
        <div className="row" key={i} aria-hidden="true"><i style={{ width: "60%" }} /><div><i className="tall" style={{ width: `${70 - (i % 3) * 12}%` }} /><i /><i style={{ width: "85%" }} /></div><i style={{ width: "50%" }} /></div>
      ))}
    </div>
  );
}

/** Nothing came, and this browser has no earlier copy. */
export function Failed({ retry }: { retry: () => void }) {
  return (
    <div className="closed" role="alert">
      <p className="serif">The list didn&rsquo;t load. This is usually a brief hiccup.</p>
      <button className="apply" onClick={retry}>Try again</button>
    </div>
  );
}
