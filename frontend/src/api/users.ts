import { api } from "../lib/api";
import type { Role, User } from "../lib/types";

export interface NewUser {
  email: string;
  full_name: string;
  role: Role;
  password: string;
}

export const listUsers = () => api<User[]>("/users");

export const createUser = (body: NewUser) => api<User>("/users", { method: "POST", json: body });

export const setUserActive = (id: string, active: boolean) =>
  api<User>(`/users/${id}`, { method: "PATCH", json: { active } });
