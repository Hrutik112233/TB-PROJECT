import { ApiError } from "./api";

// The message to show a user for any thrown value. Only API errors carry a
// message the server wrote for people; anything else gets the fallback.
export function messageOf(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}
