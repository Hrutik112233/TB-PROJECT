import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import type { Encounter } from "../lib/types";

export function NewEncounterPage() {
  const navigate = useNavigate();
  const today = new Date().toISOString().slice(0, 10);
  const [patientId, setPatientId] = useState("");
  const [age, setAge] = useState("");
  const [sex, setSex] = useState("female");
  const [date, setDate] = useState(today);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const enc = await api<Encounter>("/encounters", {
        method: "POST",
        json: { patient_pseudo_id: patientId.trim(), age_years: Number(age), sex, encounter_date: date },
      });
      navigate(`/encounters/${enc.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>New screening</h1>
      <p className="muted">Use the site's patient code only. Do not enter a name, phone number or national ID.</p>
      <form className="card" onSubmit={onSubmit}>
        <label>
          <span>Patient code</span>
          <input required minLength={4} maxLength={64} value={patientId} onChange={(e) => setPatientId(e.target.value)} />
        </label>
        <label>
          <span>Age (years)</span>
          <input type="number" required min={0} max={120} inputMode="numeric" value={age} onChange={(e) => setAge(e.target.value)} />
        </label>
        <fieldset>
          <legend>Sex</legend>
          <div className="radio-row">
            {[["female", "Female"], ["male", "Male"], ["other", "Other"], ["unknown", "Prefer not to say"]].map(([v, l]) => (
              <label key={v}>
                <input type="radio" name="sex" value={v} checked={sex === v} onChange={() => setSex(v)} />
                {l}
              </label>
            ))}
          </div>
        </fieldset>
        <label>
          <span>Date of visit</span>
          <input type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" disabled={busy}>{busy ? "Saving…" : "Start screening"}</button>
      </form>
    </>
  );
}
