import { useCallback, useEffect, useState } from "react";
import { getDashboard, type DateRange } from "../api/dashboard";
import { messageOf } from "../lib/errors";
import { useInterval } from "../lib/live";
import type { DashboardMetrics } from "../lib/types";

const REFRESH_MS = 15000;

// Aggregate metrics for a date range, refreshed on an interval.
export function useDashboard(range: DateRange) {
  const [data, setData] = useState<DashboardMetrics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      setData(await getDashboard(range));
      setUpdatedAt(Date.now());
      setError(null);
    } catch (err) {
      setError(messageOf(err, "Could not load the dashboard."));
    }
  }, [range.from, range.to]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    void refresh();
  }, [refresh]);
  useInterval(() => void refresh(), REFRESH_MS);

  return { data, error, updatedAt, refresh };
}
