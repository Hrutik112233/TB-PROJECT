import { useEffect, useState } from "react";
import { fetchAudio } from "../../api/encounters";
import { messageOf } from "../../lib/errors";
import type { Recording } from "../../lib/types";

export function RecordingList({ recordings }: { recordings: Recording[] }) {
  return (
    <section aria-labelledby="clips-heading" className="card">
      <h2 id="clips-heading" style={{ marginTop: 0 }}>Cough recordings</h2>
      {recordings.length === 0 && <p className="muted">No recordings kept.</p>}
      <ul className="list">
        {recordings.map((r) => (
          <li key={r.id}>
            <AudioClip recording={r} />
          </li>
        ))}
      </ul>
    </section>
  );
}

// Plays one clip. The audio is fetched with the user's token, so it is never a public URL.
function AudioClip({ recording }: { recording: Recording }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url);
  }, [url]);

  async function load() {
    try {
      setUrl(URL.createObjectURL(await fetchAudio(recording.id)));
    } catch (err) {
      setError(messageOf(err, "Could not play this clip."));
    }
  }

  const good = recording.quality_status === "passed";
  return (
    <div className="stack">
      <div className="row between">
        <span>
          Clip {recording.seq}{" "}
          <span className={good ? "cat-LOW" : "cat-HIGH"}>{good ? "✓ Good" : "✗ Not usable"}</span>
        </span>
        {!url && <button type="button" className="secondary small-btn" onClick={() => void load()}>Play</button>}
      </div>
      {url && <audio controls src={url} preload="none" style={{ width: "100%" }} />}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
