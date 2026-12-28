// What both the browser and the server parts use: which columns the site reads, and how a
// title is tidied for display. No "use client" here, so server files can call these too.

export const COLS = "id,company_id,company,title,location_city,work_mode,links,posted_at,first_seen_at,listed_at,experience_min,experience_max,role_type,summary";
export const COMPANY_COLS = "id,name,company_key,sector";
export const supabaseUrl = () => process.env.NEXT_PUBLIC_SUPABASE_URL!.replace(/\/rest\/v1\/?$/, "").replace(/\/$/, "");

// Short forms that stay as written when an ALL-CAPS title is put into ordinary case.
const KEEP = new Map(("FP&A M&A R&D L&D P&L AI IT HR PMO CEO CFO COO CTO CMO CXO VP AVP SVP EVP AGM DGM GM ESG CSR GTM B2B B2C D2C SaaS KYC AML FS IB PE VC SCM CRM ERP UX UI QA APAC EMEA "
  + "MBA BFSI FMCG NBFC MSME SME KPI SAP GCC US UK UAE II III IV").split(" ").map((w) => [w.toUpperCase(), w]));
const SMALL = new Set(["and", "of", "for", "in", "the", "to", "at", "on", "with", "a", "an", "or"]);
const METROS = ["mumbai", "navi mumbai", "bombay", "delhi", "new delhi", "delhi ncr", "ncr", "gurgaon", "gurugram", "noida", "bangalore",
  "bengaluru", "hyderabad", "chennai", "pune", "kolkata", "ahmedabad", "kochi"];

/** A posting's title made fit to show: stray codes, shouting, loose punctuation and a city that
 *  only repeats where the role is are taken off. Safe rules only; never returns nothing. */
export function tidy(title: string, cities: (string | null | undefined)[] = []): string {
  const original = (title ?? "").replace(/\s+/g, " ").trim();
  let t = original
    .replace(/^\(\s*\d+\s*(?:[-–]|to)?\s*\d*\s*%\s*\)\s*/i, "")        // "(80 - 100%) Product Manager"
    .replace(/^\d{4,}\s*[-–_:]\s*(?=\D)/, "");                          // "3779833-Manager"
  t = /\s/.test(t) ? t.replace(/\s*_+\s*/g, " – ") : t.replace(/_+/g, " ");

  if (!/[a-z]/.test(t) && (t.match(/[A-Z]/g) ?? []).length > 5) {       // "PROJECT MANAGER"
    let first = true;
    t = t.replace(/[A-Z0-9&']+/g, (w) => {
      const low = w.toLowerCase(), was = first;
      first = false;
      if (KEEP.has(w)) return KEEP.get(w)!;
      if (!was && SMALL.has(low)) return low;
      return low.replace(/^[a-z]/, (c) => c.toUpperCase());
    });
  }

  t = t.replace(/\s*\|\s*/g, " | ")
    .replace(/(\d)\s*[–—]\s*(\d)/g, "$1\u0001$2").replace(/\s*[–—]\s*/g, " – ").replace(/\u0001/g, "–")
    .replace(/\s+-+\s*|\s*-+\s+/g, " – ")                               // "Consultant- AI"
    .replace(/\s+\/\s*|\s*\/\s+/g, " / ")
    .replace(/\(\s+/g, "(").replace(/\s+\)/g, ")").replace(/(\w)\(/g, "$1 (").replace(/\)(\w)/g, ") $1")
    .replace(/\s+/g, " ").replace(/^[\s–|,/-]+|[\s–|,/-]+$/g, "");

  const known = new Set([...METROS, ...cities.filter(Boolean).map((c) => c!.toLowerCase())]);
  const onlyCities = (s: string) => {
    const parts = s.split(/\s*(?:,|\/|&|\band\b|\bor\b)\s*/i).map((p) => p.trim().toLowerCase()).filter(Boolean);
    return parts.length > 0 && parts.some((p) => known.has(p)) && parts.every((p) => known.has(p) || p === "india");
  };
  // "Manager | M&A Tax | Mumbai | Mergers & Acquisitions (Tax)": a city between bars goes.
  const bars = t.split(" | ");
  if (bars.length > 1 && bars.some((b) => !onlyCities(b))) t = bars.filter((b) => b.trim() && !onlyCities(b)).join(" | ");
  for (let again = true; again; ) {                                      // "… - Bangalore", "…(Delhi)"
    again = false;
    const dash = t.match(/^(.+)\s–\s([^–|()]+)$/), paren = t.match(/^(.+?)\s*\(([^()]+)\)$/);
    for (const m of [dash, paren]) if (m && onlyCities(m[2])) { t = m[1].trim(); again = true; break; }
  }
  const segs = t.split(/ (?:–|\|) /);                                    // "… - Strategy - Strategy"
  if (segs.length > 1 && segs.slice(0, -1).some((s) => s.toLowerCase() === segs.at(-1)!.toLowerCase())) t = t.slice(0, t.lastIndexOf(segs.at(-1)!)).trim();
  t = t.replace(/^[\s–|,/-]+|[\s–|,/-]+$/g, "").trim();
  return t || original || title;
}
