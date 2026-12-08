import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Shortlist",
  description: "Open roles at a chosen list of companies, checked for fit with an MBA and a few years of experience.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="top">
          <Link href="/" className="brand">Shortlist</Link>
          <nav>
            <Link href="/">Roles</Link>
            <Link href="/companies">Companies</Link>
          </nav>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
