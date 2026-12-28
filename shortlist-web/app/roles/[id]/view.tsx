"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ROLE_TYPES, SECTORS, ago, detail, markSeen, place, siteOf, useApplied, useData, vote, when, years, type Detail } from "@/lib/data";
import { Failed, Skeleton } from "../../chrome";
import { RoleRow, Star, lastList, rolesAt } from "../../roles";

export default function RoleView() {
  const id = Number(useParams().id);
  const router = useRouter();
  const { roles, companies, failed, retry } = useData();
  const applied = useApplied();
  const r = roles?.find((x) => x.places.some((p) => p.id === id));
  const [got, setGot] = useState<{ id: number; d: Detail | null } | null>(null);
  const [told, setTold] = useState<{ id: number; how: "sending" | "done" | "failed" } | null>(null);
  useEffect(() => {
    if (!r) return;
    let live = true;
    detail(r).then((d) => { if (live) setGot({ id, d }); }, () => { if (live) setGot({ id, d: null }); });
    return () => { live = false; };
  }, [id, r]);
  useEffect(() => { if (r) markSeen(r); }, [r]);

  if (failed) return <Failed retry={retry} />;
  if (!roles || !companies) return <Skeleton rows={4} />;
  if (!r) return (
    <div className="closed">
      <h1>This role has closed or moved</h1>
      <p className="serif">It has either been filled or taken down, or it was posted more than a month ago. We only keep roles from the last 31 days.</p>
      <Link className="apply" href="/">See the roles open now</Link>
    </div>
  );

  const company = companies.find((c) => c.id === r.company_id);
  const d = got?.id === id ? got.d : null;
  const waiting = got?.id !== id;
  const pay = d?.salary_min_lpa
    ? `₹${d.salary_min_lpa}${d.salary_max_lpa && d.salary_max_lpa !== d.salary_min_lpa ? `–${d.salary_max_lpa}` : ""} LPA` : null;
  const type = ROLE_TYPES[r.role_type] ?? r.role_type;
  const others = roles.filter((x) => x.role_type === r.role_type && x.id !== r.id && x.company_id !== r.company_id).slice(0, 3);
  const sitesOf = (links: string[]) => [...new Map(links.map((l) => [siteOf(l), l])).entries()];
  const cities = [...new Set(r.places.map(place))];
  const back = lastList(r.id);
  const sent = told?.id === r.id ? told.how : null;
  const tell = () => {
    setTold({ id: r.id, how: "sending" });
    vote(r.id, "not_for_us").then(() => setTold({ id: r.id, how: "done" }),
      (e) => { console.error("Shortlist: could not send the note.", e); setTold({ id: r.id, how: "failed" }); });
  };
  const isApplied = applied.has(r);
  const first = r.places.length === 1 ? sitesOf(r.links)[0] : undefined;
  const thin = !waiting && !d?.duties.length && !d?.looking_for.length;

  return (
    <div className="job">
      <Link className="back" href={back.href} onClick={(e) => { if (back.cameFromList) { e.preventDefault(); router.back(); } }}>← All roles</Link>
      <div className="kicker">{type}</div>
      <h1>{r.title}</h1>
      <div className="byline serif">
        at <Link href={rolesAt(r.company)} title={`All open roles at ${r.company}`}>{r.company}</Link>
        {company && SECTORS[company.sector] ? `, ${SECTORS[company.sector]}` : ""} · {cities.length > 3 ? `${cities.length} cities` : cities.join(", ")}
      </div>
      <div className="cols">
        <div>
          {r.summary && <p className="standfirst serif">{r.summary}</p>}
          {!!d?.duties.length && <><h4>What the job is</h4><ul>{d.duties.map((x, i) => <li key={i}>{x}</li>)}</ul></>}
          {!!d?.looking_for.length && <><h4>What they are looking for</h4><ul>{d.looking_for.map((x, i) => <li key={i}>{x}</li>)}</ul></>}
          {!!d?.key_skills.length && <><h4>Skills named in the post</h4><div className="skills">{d.key_skills.map((x, i) => <span key={i}>{x}</span>)}</div></>}
          {thin && <p className="thin">We have not written up the detail of this role yet. The original posting has it in full.</p>}
        </div>
        <aside className="side">
          <dl>
            <dt>Experience</dt><dd>{years(r) ?? "Not stated"}</dd>
            <dt>Where</dt>
            <dd>{cities.length === 1
              ? `${cities[0]}${r.location_city && r.work_mode && r.work_mode !== "onsite" ? `, ${r.work_mode}` : ""}`
              : `${cities.length} cities`}</dd>
            {pay && <><dt>Pay</dt><dd>{pay}</dd></>}
            <dt>Posted</dt><dd>{ago(when(r))}</dd>
            {d?.employment_type && <><dt>Type</dt><dd>{d.employment_type.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}</dd></>}
          </dl>
          {r.places.length === 1 ? sitesOf(r.links).map(([name, link], i) => (
            <a key={link} className={`apply${i ? " two" : ""}`} href={link} target="_blank" rel="noopener noreferrer">Open posting on {name} ↗</a>
          )) : (
            <div className="places" id="places">
              <div className="lab">Pick a city to open its posting</div>
              {r.places.map((p) => (
                <div key={p.id}>
                  <b>{place(p)}</b>
                  <span>{sitesOf(p.links).map(([name, link]) => (
                    <a key={link} href={link} target="_blank" rel="noopener noreferrer">{name} ↗</a>
                  ))}</span>
                </div>
              ))}
            </div>
          )}
          <Star r={r} label />
          <button type="button" className={`star wide mark${isApplied ? " on" : ""}`} aria-pressed={isApplied} onClick={() => applied.toggle(r)}>
            {isApplied ? "Applied ✓" : "Mark as applied"}
          </button>
          <button className="nfu" disabled={sent === "sending" || sent === "done"} onClick={tell}>
            {sent === "done" ? "Thanks, noted." : sent === "sending" ? "Sending…" : sent === "failed" ? "Couldn’t send that. Try again" : "Not a fit for this list? Tell us"}
          </button>
          <div className="sidenote">We write this page from the company&rsquo;s own posting. Always read the original before you apply.</div>
        </aside>
      </div>
      {!!others.length && (
        <div className="more">
          <div className="kicker">More in {type}</div>
          {others.map((o) => <RoleRow key={o.id} r={o} sector={companies.find((c) => c.id === o.company_id)?.sector} more={false} />)}
        </div>
      )}
      <div className="bar">
        {first
          ? <a className="apply" href={first[1]} target="_blank" rel="noopener noreferrer">Open posting on {first[0]} ↗</a>
          : <a className="apply" href="#places">Pick a city to open its posting</a>}
        <Star r={r} label="short" />
      </div>
    </div>
  );
}
