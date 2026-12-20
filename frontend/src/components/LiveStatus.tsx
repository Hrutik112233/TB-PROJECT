import { useNow } from "../lib/live";

// "Live · your site · updated 4 s ago" line shown on self-refreshing views.
export function LiveStatus({ updatedAt, busy = false, label }: { updatedAt: number | null; busy?: boolean; label?: string }) {
  const now = useNow(1000);
  const ago = updatedAt === null ? null : Math.max(0, Math.round((now - updatedAt) / 1000));
  const state = busy ? "Processing cases, updating every 3 s" : "Live";
  return (
    <p className="live-status muted small" aria-live="off">
      <span className={`live-dot ${busy ? "live-dot--busy" : ""}`} aria-hidden="true" />
      {state}
      {label ? ` · ${label}` : ""}
      {" · "}
      {ago === null ? "loading" : `updated ${ago} s ago`}
    </p>
  );
}
