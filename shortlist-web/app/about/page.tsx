// How the list is put together, in plain words. Nothing here is read from the database.
import type { Metadata } from "next";
import Link from "next/link";

const blurb = "Where Shortlist finds its roles, how it gathers them each day, and how it decides what to keep.";
export const metadata: Metadata = {
  title: "How it works",
  description: blurb,
  openGraph: { title: "How Shortlist works", description: blurb, siteName: "Shortlist", type: "article" },
};

export default function About() {
  return (
    <div className="about">
      <Link className="back" href="/">← All roles</Link>
      <div className="kicker">How it works</div>
      <h1>A short list, made from a very long one</h1>
      <p className="standfirst serif">
        Job boards show you everything. Shortlist starts from the companies, gathers every role they
        have open, and keeps only the ones an MBA with a few years of experience would take.
        Roughly one role in ten makes it.
      </p>

      <ol className="steps">
        <li>
          <h4>We start with companies, not keywords</h4>
          <p>The list covers about 880 companies, chosen by hand: consulting firms, banks and investors,
            fintechs, tech and internet companies, consumer brands, healthcare, industrials, conglomerates,
            media, real estate, and policy and social impact. If a company is not on the list, its roles
            are not here, however good the title sounds.</p>
        </li>
        <li>
          <h4>Every day we gather what they have open</h4>
          <p>A daily run looks in three kinds of places: each company&rsquo;s own careers page where it
            has one we can read, LinkedIn searched company by company, and the job boards Naukri,
            IIMjobs and Indeed. The same role found in two places is kept once, with both links.</p>
        </li>
        <li>
          <h4>Rules turn away the obvious misses</h4>
          <p>Most open roles at any company are not MBA roles: engineers, sales staff with a quota,
            support, internships, and heads of function with twenty years behind them. Simple rules on
            the title and the experience asked for remove these first. That is the bulk of what we find.</p>
        </li>
        <li>
          <h4>The rest are read, one by one</h4>
          <p>What the rules cannot place is read in full by an AI model (Claude), with one question:
            would someone with an MBA and two to eight years of work take this job? If yes, the role
            is put under one of eight types: leadership programmes, founder&rsquo;s office, strategy and CEO&rsquo;s office,
            consulting, product, banking, investing and finance, business, category and growth, or
            programmes and operations. If no, it is left out.</p>
        </li>
        <li>
          <h4>Each role gets a plain write-up</h4>
          <p>The summary and the &ldquo;what the job is&rdquo; points on a role&rsquo;s page are written from the
            company&rsquo;s own posting, in plain words, so you can judge it in a minute. A role is
            listed only once it has its write-up, so a new role can take up to a day to appear, and
            one whose posting says too little to write from is left out.</p>
        </li>
        <li>
          <h4>Old roles leave</h4>
          <p>A role stays for 31 days from when it was posted, or until we stop seeing it at its
            source. The same role posted in several cities appears once, with every city on it.</p>
        </li>
      </ol>

      <div className="caveats">
        <h4>What to keep in mind</h4>
        <ul>
          <li>We do not take applications. Every role links to the original posting, and that is where you apply.</li>
          <li>The write-ups are made by a machine reading the posting. Read the original before you apply.</li>
          <li>The sorting is not perfect. If a role does not belong, the &ldquo;Not a fit for this list?&rdquo; link on its page tells us.</li>
          <li>There are no accounts. The roles you save, mark as applied or open are remembered in this browser only.</li>
          <li>Nobody pays to be listed, and nothing here is an advertisement.</li>
        </ul>
      </div>
    </div>
  );
}
