import { useCallback, useEffect, useState } from "react";
import { getEncounter } from "../api/encounters";
import { messageOf } from "../lib/errors";
import { useInterval } from "../lib/live";
import { isInFlight } from "../lib/policy";
import type { EncounterDetail } from "../lib/types";

const POLL_MS = 2000;

// One encounter, kept current. Polls while the worker is still processing it (SPEC §7.1).
export function useEncounter(id: string) {
  const [detail, setDetail] = useState<EncounterDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setDetail(await getEncounter(id));
      setError(null);
    } catch (err) {
      setError(messageOf(err, "Could not load this case."));
    }
  }, [id]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const polling = detail !== null && isInFlight(detail.status);
  useInterval(() => void reload(), polling ? POLL_MS : null);

  return { detail, error, reload };
}
