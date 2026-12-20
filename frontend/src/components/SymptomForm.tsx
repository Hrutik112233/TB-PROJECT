import { useEffect, useState } from "react";
import { getSymptoms, saveSymptoms } from "../api/encounters";
import { messageOf } from "../lib/errors";
import type { SymptomField, SymptomsResponse } from "../lib/types";
import { ProgressBar } from "./Motion";

type Answers = Record<string, unknown>;

interface Props {
  encounterId: string;
  locked: boolean;
  onSaved: () => void;
}

function applies(field: SymptomField, answers: Answers): boolean {
  if (!field.applies_when) return true;
  return Object.entries(field.applies_when).every(([k, v]) => answers[k] === v);
}

export function SymptomForm({ encounterId, locked, onSaved }: Props) {
  const [schema, setSchema] = useState<SymptomsResponse | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  useEffect(() => {
    getSymptoms(encounterId)
      .then((s) => {
        setSchema(s);
        setAnswers(s.answers ?? {});
      })
      .catch((err) => setError(messageOf(err, "Could not load the questionnaire.")));
  }, [encounterId]);

  if (!schema) return <p className="muted">{error ?? "Loading questionnaire…"}</p>;

  const set = (key: string, value: unknown) => setAnswers((prev) => ({ ...prev, [key]: value }));

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const body = { answers: Object.fromEntries(Object.entries(answers).filter(([, v]) => v !== undefined)) };
      await saveSymptoms(encounterId, body.answers);
      setSavedAt(new Date().toLocaleTimeString());
      onSaved();
    } catch (err) {
      setError(messageOf(err, "Could not save the answers."));
    } finally {
      setSaving(false);
    }
  }

  const visible = schema.fields.filter((f) => applies(f, answers));
  const missing = visible.filter((f) => answers[f.key] === undefined || answers[f.key] === null || answers[f.key] === "").length;

  return (
    <section aria-labelledby="symptoms-heading">
      <h2 id="symptoms-heading">Symptoms</h2>
      <p className="muted">Answer every question before submitting. Unanswered questions block submission.</p>
      <ProgressBar value={visible.length - missing} max={visible.length} label="Questions answered" />
      <p className="muted small" aria-live="polite">{visible.length - missing} of {visible.length} answered</p>
      {visible.map((field) =>
        field.kind === "bool" ? (
          <fieldset key={field.key} disabled={locked}>
            <legend>{field.label}</legend>
            <div className="radio-row">
              {[
                [true, "Yes"],
                [false, "No"],
              ].map(([value, text]) => (
                <label key={String(value)}>
                  <input
                    type="radio"
                    name={field.key}
                    checked={answers[field.key] === value}
                    onChange={() => set(field.key, value)}
                  />
                  {text}
                </label>
              ))}
            </div>
          </fieldset>
        ) : (
          <label key={field.key}>
            <span>{field.label} {field.key === "cough_duration_weeks" ? "(weeks)" : "(days)"}</span>
            <input
              type="number"
              inputMode="numeric"
              min={field.min}
              max={field.max}
              disabled={locked}
              value={(answers[field.key] as number | undefined) ?? ""}
              onChange={(e) => set(field.key, e.target.value === "" ? undefined : Number(e.target.value))}
            />
          </label>
        ),
      )}

      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <button type="button" onClick={() => void save()} disabled={locked || saving}>
          {saving ? "Saving…" : "Save answers"}
        </button>
        <span className="muted small" aria-live="polite">
          {missing > 0 ? `${missing} question${missing === 1 ? "" : "s"} still unanswered` : "All questions answered"}
          {savedAt && ` · saved ${savedAt}`}
        </span>
      </div>
    </section>
  );
}
