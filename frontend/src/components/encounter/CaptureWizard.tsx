import { useState } from "react";
import { submitEncounter } from "../../api/encounters";
import { messageOf } from "../../lib/errors";
import { MAX_RECORDINGS, MIN_USABLE_RECORDINGS, canSubmit } from "../../lib/policy";
import type { Encounter, EncounterDetail, Recording } from "../../lib/types";
import { AudioPanel } from "../AudioPanel";
import { SymptomForm } from "../SymptomForm";

type Step = 1 | 2 | 3;

interface Props {
  encounter: EncounterDetail;
  recordings: Recording[];
  onChanged: () => void;
  onSubmitted: (enc: Encounter) => void;
}

// The health worker's three-step draft flow: audio, symptoms, submit (SPEC §7.1).
export function CaptureWizard({ encounter, recordings, onChanged, onSubmitted }: Props) {
  const [step, setStep] = useState<Step>(1);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const usable = recordings.filter((r) => r.quality_status === "passed").length;
  const symptomsComplete = encounter.symptoms?.complete ?? false;
  const ready = canSubmit({ role: "health_worker", status: encounter.status, usableRecordings: usable, symptomsComplete });

  async function submit() {
    setSubmitting(true);
    setSubmitError(null);
    try {
      onSubmitted(await submitEncounter(encounter.id));
    } catch (err) {
      setSubmitError(messageOf(err, "Could not submit. Try again."));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <ol className="steps" aria-label="Screening steps">
        <StepButton n={1} label="Cough" current={step} done={usable >= MIN_USABLE_RECORDINGS} onSelect={setStep} />
        <StepButton n={2} label="Symptoms" current={step} done={symptomsComplete} onSelect={setStep} />
        <StepButton n={3} label="Submit" current={step} done={false} onSelect={setStep} />
      </ol>

      {encounter.last_error === "INSUFFICIENT_USABLE_AUDIO" && (
        <p className="error" role="alert">
          Not enough usable cough recordings. Record {MIN_USABLE_RECORDINGS} good coughs and submit again.
        </p>
      )}

      {step === 1 && (
        <AudioPanel
          encounterId={encounter.id}
          recordings={recordings}
          minUsable={MIN_USABLE_RECORDINGS}
          maxRecordings={MAX_RECORDINGS}
          onChanged={onChanged}
        />
      )}
      {step === 2 && <SymptomForm encounterId={encounter.id} locked={false} onSaved={onChanged} />}
      {step === 3 && (
        <section aria-labelledby="submit-heading">
          <h2 id="submit-heading">Submit for screening</h2>
          <ul className="small">
            <li>{usable >= MIN_USABLE_RECORDINGS ? "✓" : "✗"} At least {MIN_USABLE_RECORDINGS} usable cough recordings ({usable} so far)</li>
            <li>{symptomsComplete ? "✓" : "✗"} All symptom questions answered</li>
          </ul>
          {submitError && <p className="error" role="alert">{submitError}</p>}
          <button type="button" onClick={() => void submit()} disabled={!ready || submitting}>
            {submitting ? "Submitting…" : "Submit screening"}
          </button>
          <p className="muted small">Once submitted, recordings and answers are locked.</p>
        </section>
      )}
    </>
  );
}

function StepButton({ n, label, current, done, onSelect }: {
  n: number;
  label: string;
  current: Step;
  done: boolean;
  onSelect: (s: Step) => void;
}) {
  const step = n as Step;
  return (
    <li aria-current={current === step ? "step" : undefined} className={done ? "done" : undefined}>
      <button type="button" className="secondary small-btn" onClick={() => onSelect(step)}>
        {n}. {label}
      </button>
    </li>
  );
}
