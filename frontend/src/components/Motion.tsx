import { useEffect, useRef, useState } from "react";
import { CATEGORY_LABEL } from "../lib/labels";
import { prefersReducedMotion } from "../lib/live";

// Animates an integer from its previous value to `value`.
export function CountUp({ value, duration = 600 }: { value: number; duration?: number }) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);

  useEffect(() => {
    if (prefersReducedMotion()) {
      setShown(value);
      from.current = value;
      return;
    }
    const begin = from.current;
    const start = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setShown(Math.round(begin + (value - begin) * eased));
      if (p < 1) {
        frame = requestAnimationFrame(step);
      } else {
        from.current = value;
      }
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, duration]);

  return <>{shown}</>;
}

// Horizontal bars whose lengths are proportional to each category's share, animated on change.
export function RiskBars({ counts }: { counts: Record<string, number> }) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return (
    <ul className="bars" aria-label="Risk category share">
      {Object.entries(CATEGORY_LABEL).map(([key, label]) => {
        const n = counts[key] ?? 0;
        const pct = total ? Math.round((n / total) * 100) : 0;
        return (
          <li key={key} className="bars__row">
            <span className={`bars__label cat-${key}`}>{label}</span>
            <span className="bars__track" aria-hidden="true">
              <span className={`bars__fill fill-${key}`} style={{ width: `${pct}%` }} />
            </span>
            <strong className="bars__value">
              <CountUp value={n} />
            </strong>
          </li>
        );
      })}
    </ul>
  );
}

// Live input level, 0..1, shown while a cough is being recorded.
export function LevelMeter({ level }: { level: number }) {
  const pct = Math.round(Math.max(0, Math.min(1, level)) * 100);
  return (
    <div className="meter" role="meter" aria-label="Microphone level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
      <div className="meter__fill" style={{ width: `${pct}%` }} />
    </div>
  );
}

// Completion bar that eases to its new value.
export function ProgressBar({ value, max, label }: { value: number; max: number; label: string }) {
  const pct = max ? Math.round((value / max) * 100) : 0;
  return (
    <div className="progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={value}>
      <div className="progress__fill" style={{ width: `${pct}%` }} />
    </div>
  );
}
