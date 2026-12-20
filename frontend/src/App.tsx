import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import type { ReactNode } from "react";
import { useAuth } from "./lib/auth";
import { ROLE_LABEL } from "./lib/labels";
import type { Role } from "./lib/types";
import { LoginPage } from "./pages/LoginPage";
import { EncounterListPage } from "./pages/EncounterListPage";
import { NewEncounterPage } from "./pages/NewEncounterPage";
import { EncounterPage } from "./pages/EncounterPage";
import { DashboardPage } from "./pages/DashboardPage";
import { UsersPage } from "./pages/UsersPage";

function RequireRole({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (!roles.includes(user.role)) return <Navigate to="/encounters" replace />;
  return <>{children}</>;
}

function Shell({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  const canDashboard = user.role === "admin" || user.role === "researcher";
  return (
    <>
      <header className="app-header">
        <div className="app-header__inner">
          <Link to="/encounters" className="brand">TB Screening</Link>
          <nav aria-label="Main">
            <Link to="/encounters">Cases</Link>
            {(user.role === "health_worker" || user.role === "admin") && <Link to="/encounters/new">New screening</Link>}
            {canDashboard && <Link to="/dashboard">Dashboard</Link>}
            {user.role === "admin" && <Link to="/admin/users">Users</Link>}
          </nav>
          <div className="who">
            <span>{user.full_name || user.email}</span>
            <span className="muted">{ROLE_LABEL[user.role]}</span>
            <button type="button" className="secondary" onClick={() => void logout()}>Log out</button>
          </div>
        </div>
      </header>
      <div className="notice" role="note">
        Screening support only. This tool does not diagnose tuberculosis.
      </div>
      <main className="container">{children}</main>
    </>
  );
}

export default function App() {
  const { ready } = useAuth();
  if (!ready) return <p className="container">Loading…</p>;

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/encounters" element={<Shell><EncounterListPage /></Shell>} />
        <Route
          path="/encounters/new"
          element={<Shell><RequireRole roles={["health_worker", "admin"]}><NewEncounterPage /></RequireRole></Shell>}
        />
        <Route path="/encounters/:id" element={<Shell><EncounterPage /></Shell>} />
        <Route
          path="/dashboard"
          element={<Shell><RequireRole roles={["admin", "researcher"]}><DashboardPage /></RequireRole></Shell>}
        />
        <Route
          path="/admin/users"
          element={<Shell><RequireRole roles={["admin"]}><UsersPage /></RequireRole></Shell>}
        />
        <Route path="*" element={<Navigate to="/encounters" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
