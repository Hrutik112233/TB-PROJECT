import { api } from "../lib/api";
import { toQuery } from "../lib/query";
import type { DashboardMetrics } from "../lib/types";

export interface DateRange {
  from?: string;
  to?: string;
}

export const getDashboard = (range: DateRange) =>
  api<DashboardMetrics>(`/dashboard${toQuery({ from: range.from, to: range.to })}`);

export const getAggregateCsv = (range: DateRange) =>
  api<Blob>(`/exports/aggregate.csv${toQuery({ from: range.from, to: range.to })}`, { raw: true });
