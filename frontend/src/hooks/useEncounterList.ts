import { useCallback, useEffect, useState } from "react";
import { listEncounters, type EncounterFilters } from "../api/encounters";
import { messageOf } from "../lib/errors";
import { useInterval } from "../lib/live";
import { isInFlight } from "../lib/policy";
import type { ListItem } from "../lib/types";

const BUSY_MS = 3000;
const IDLE_MS = 15000;

// Paginated, filterable case list that refreshes itself: quickly while any case is in flight.
export function useEncounterList(filters: EncounterFilters) {
  const [items, setItems] = useState<ListItem[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);

  const load = useCallback(
    async (from: string | null, replace: boolean) => {
      setLoading(true);
      try {
        const page = await listEncounters(filters, from);
        setItems((prev) => (replace ? page.items : [...prev, ...page.items]));
        setCursor(page.next_cursor);
        setUpdatedAt(Date.now());
        setError(null);
      } catch (err) {
        setError(messageOf(err, "Could not load cases."));
      } finally {
        setLoading(false);
      }
    },
    [filters],
  );

  useEffect(() => {
    void load(null, true);
  }, [load]);

  const busy = items.some((i) => isInFlight(i.status));
  useInterval(() => void load(null, true), busy ? BUSY_MS : IDLE_MS);

  return {
    items,
    loading,
    error,
    updatedAt,
    busy,
    hasMore: cursor !== null,
    refresh: () => load(null, true),
    loadMore: () => load(cursor, false),
  };
}
