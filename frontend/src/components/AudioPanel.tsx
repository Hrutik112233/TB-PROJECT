import { useEffect, useRef, useState } from "react";
import { deleteRecording, uploadRecording } from "../api/encounters";
import { messageOf } from "../lib/errors";
import { QUALITY_HINT, QUALITY_REASON_LABEL } from "../lib/labels";
import { startRecording, type ActiveRecording } from "../lib/wav";
import { LevelMeter } from "./Motion";
import type { Recording } from "../lib/types";

const MAX_CLIP_SECONDS = 10;
const ACCEPTED = ".wav,.mp3,.flac,.ogg,audio/wav,audio/mpeg,audio/flac,audio/ogg";

interface Props {
  encounterId: string;
  recordings: Recording[];
  minUsable: number;
  maxRecordings: number;
  onChanged: () => void;
}

export function AudioPanel({ encounterId, recordings, minUsable, maxRecordings, onChanged }: Props) {
  const [recording, setRecording] = useState<ActiveRecording | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [level, setLevel] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [micDenied, setMicDenied] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const active = recordings.filter((r) => !r.purged);
  const usable = active.filter((r) => r.quality_status === "passed").length;
  const pending = active.filter((r) => r.quality_status === "pending").length;
  const full = active.length >= maxRecordings;

  useEffect(() => () => recording?.cancel(), [recording]);

  async function upload(blob: Blob, filename: string, source: "browser" | "upload") {
    setBusy(true);
    setError(null);
    try {
      await uploadRecording(encounterId, blob, filename, source);
      onChanged();
    } catch (err) {
      setError(messageOf(err, "The clip could not be saved. Try again."));
    } finally {
      setBusy(false);
    }
  }

  async function startClip() {
    setError(null);
    setMicDenied(false);
    try {
      const rec = await startRecording(MAX_CLIP_SECONDS, {
        onTick: setElapsed,
        onLevel: setLevel,
        onAutoStop: (blob) => {
          setRecording(null);
          void upload(blob, `cough-${Date.now()}.wav`, "browser");
        },
      });
      setElapsed(0);
      setLevel(0);
      setRecording(rec);
    } catch {
      setMicDenied(true);
    }
  }

  async function stopClip() {
    if (!recording) return;
    const blob = await recording.stop();
    setRecording(null);
    await upload(blob, `cough-${Date.now()}.wav`, "browser");
  }

  async function remove(id: string) {
    setBusy(true);
    try {
      await deleteRecording(id);
      onChanged();
    } catch (err) {
      setError(messageOf(err, "Could not remove the clip."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="audio-heading">
      <h2 id="audio-heading">Cough recordings</h2>
      <p className="muted">
        Record {minUsable} to {maxRecordings} coughs. Ask the patient to cough clearly near the phone.
      </p>
      <p>
        <strong>{usable}</strong> usable of {minUsable} needed
        {pending > 0 && <span className="muted"> · {pending} being checked</span>}
      </p>

      {recording && (
        <div className="recording-live" aria-live="off">
          <span className="rec-dot" aria-hidden="true" />
          <span className="small">Recording. Speak or cough near the phone.</span>
          <LevelMeter level={level} />
        </div>
      )}

      {micDenied && (
        <p className="error" role="alert">
          The app cannot use the microphone. Allow microphone access in the browser, or upload a WAV file instead.
        </p>
      )}

      <div className="row">
        {!recording ? (
          <button type="button" onClick={() => void startClip()} disabled={busy || full}>
            Record a cough
          </button>
        ) : (
          <button type="button" className="danger" onClick={() => void stopClip()}>
            Stop · <span className="timer">{elapsed.toFixed(1)} s</span>
          </button>
        )}
        <button type="button" className="secondary" onClick={() => fileInput.current?.click()} disabled={busy || full || !!recording}>
          Upload audio file
        </button>
        <input
          ref={fileInput}
          type="file"
          accept={ACCEPTED}
          hidden
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) void upload(file, file.name, "upload");
          }}
        />
      </div>
      {full && <p className="muted small">The maximum of {maxRecordings} recordings has been reached.</p>}
      {error && <p className="error" role="alert">{error}</p>}

      {active.length > 0 && (
        <ol className="recording-list" style={{ listStyle: "none", padding: 0 }}>
          {active.map((r) => (
            <li key={r.id}>
              <div>
                <strong>Clip {r.seq}</strong>{" "}
                {r.quality_status === "passed" && <span className="cat-LOW">✓ Good</span>}
                {r.quality_status === "pending" && <span className="muted">Checking…</span>}
                {r.quality_status === "failed" && <span className="cat-HIGH">✗ Not usable</span>}
                {r.quality_status === "failed" && r.quality?.reasons && (
                  <div className="small">
                    {r.quality.reasons.map((code) => (
                      <div key={code}>
                        {QUALITY_REASON_LABEL[code] ?? code}. <span className="muted">{QUALITY_HINT[code] ?? ""}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <button type="button" className="secondary small-btn" onClick={() => void remove(r.id)} disabled={busy}>
                Remove
              </button>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
