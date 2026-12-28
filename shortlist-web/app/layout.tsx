import type { Metadata, Viewport } from "next";
import { Analytics } from "@vercel/analytics/next";
import Link from "next/link";
import { Dateline } from "./chrome";
import "./globals.css";

const about = "Open roles at a chosen list of companies, checked for fit with an MBA and a few years of experience.";
export const metadata: Metadata = {
  metadataBase: new URL("https://mba-shortlist.vercel.app"),
  title: { default: "Shortlist", template: "%s · Shortlist" },
  description: about,
  openGraph: { title: "Shortlist", description: about, siteName: "Shortlist", type: "website", url: "/" },
  twitter: { card: "summary_large_image", title: "Shortlist", description: about },
};
export const viewport: Viewport = { width: "device-width", initialScale: 1, viewportFit: "cover" };   // so the phone's bottom bar can clear the home indicator

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="wrap">
          <header className="top">
            <div>
              <Link href="/" className="brand serif">Shortlist</Link>
              <div className="strap serif">Roles worth an MBA&rsquo;s time, at companies worth working for.</div>
            </div>
            <Link href="/about" className="how">How it works</Link>
          </header>
          <Dateline />
          <main>{children}</main>
          <footer className="foot">
            <span><Link href="/about">How it works</Link><small>Saved, applied and opened marks are kept in this browser only.</small></span>
            <span className="stamp serif">Made by Pranav Gupta</span>
          </footer>
        </div>
        <Analytics />
      </body>
    </html>
  );
}
