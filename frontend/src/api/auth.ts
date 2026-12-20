import { api } from "../lib/api";
import type { User } from "../lib/types";

export interface Session {
  access_token: string;
  user: User;
}

export const login = (email: string, password: string) =>
  api<Session>("/auth/login", { method: "POST", json: { email, password } });

export const refreshSession = () => api<Session>("/auth/refresh", { method: "POST" });

export const startTrial = () => api<Session>("/auth/trial", { method: "POST" });

export interface AccountRequest {
  email: string;
  password: string;
  full_name: string;
  site_code: string;
}

// Creates a pending account. Nothing is granted until a site administrator approves it.
export const requestAccount = (body: AccountRequest) =>
  api<{ status: string; message: string }>("/auth/register", { method: "POST", json: body });

export const logout = () => api<void>("/auth/logout", { method: "POST" });
