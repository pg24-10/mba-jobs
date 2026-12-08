import type { Metadata } from "next";
import Link from "next/link";
import { Dateline, Pages } from "./chrome";
import "./globals.css";

export const metadata: Metadata = {
  title: "Shortlist",
  description: "Open roles at a chosen list of companies, checked for fit with an MBA and a few years of experience.",
};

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
            <Pages />
          </header>
          <Dateline />
          <main>{children}</main>
        </div>
      </body>
    </html>
  );
}
