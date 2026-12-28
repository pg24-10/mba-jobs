// The picture a shared link shows: the name and the line under it, in the site's colours.
import { ImageResponse } from "next/og";

export const alt = "Shortlist. Roles worth an MBA’s time, at companies worth working for.";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function Image() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", background: "#faf6ee", color: "#1d1a16", padding: "0 96px" }}>
        <div style={{ display: "flex", fontSize: 26, letterSpacing: 5, textTransform: "uppercase", color: "#9a3412" }}>Open roles, updated daily</div>
        <div style={{ display: "flex", fontSize: 168, fontWeight: 700, letterSpacing: -6, lineHeight: 1.05, marginTop: 10 }}>Shortlist</div>
        <div style={{ display: "flex", width: "100%", height: 3, background: "#1d1a16", marginTop: 26 }} />
        <div style={{ display: "flex", width: "100%", height: 3, background: "#1d1a16", marginTop: 6 }} />
        <div style={{ display: "flex", fontSize: 44, lineHeight: 1.3, color: "#6f675b", marginTop: 34, maxWidth: 940 }}>Roles worth an MBA’s time, at companies worth working for.</div>
      </div>
    ),
    size,
  );
}
