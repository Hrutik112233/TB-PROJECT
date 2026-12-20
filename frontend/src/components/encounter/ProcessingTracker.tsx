import type { EncounterStatus } from "../../lib/types";

const STAGES = ["Saved", "Analysing cough and symptoms", "Result ready"] as const;

// Live tracker: advances as the worker moves the case through its states.
export function ProcessingTracker({ status }: { status: EncounterStatus }) {
  const current = status === "submitted" || status === "processing" || status === "queued" ? 1 : 0;
  const busy = status === "queued";
  return (
    <section className="card tracker" role="status" aria-live="polite">
      <strong>{busy ? "The analysis service is busy." : "Analysing this screening…"}</strong>
      <ol className="tracker__steps">
        {STAGES.map((label, i) => (
          <li key={label} className={i < current ? "done" : i === current ? "active" : ""}>
            <span className="tracker__dot" aria-hidden="true" />
            {label}
          </li>
        ))}
      </ol>
      <div className="shimmer" aria-hidden="true" />
      <p className="muted small">
        {busy
          ? "Your screening is saved and will be processed automatically. You can leave this page."
          : "This usually takes a few seconds. The page updates by itself."}
      </p>
    </section>
  );
}
