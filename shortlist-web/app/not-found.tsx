import Link from "next/link";

export const metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <div className="closed">
      <h1>There is no page here</h1>
      <p className="serif">The link may be old or mistyped. The roles open now are on the front page.</p>
      <Link className="apply" href="/">See the roles open now</Link>
    </div>
  );
}
