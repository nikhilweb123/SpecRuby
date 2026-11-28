/** Demo authentication: sessions live in localStorage. Real JWT auth replaces this in Phase 4. */
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, createContext, useCallback, useContext, useMemo, useState } from "react";

import * as service from "../demo/service";
import { getDb, setActor } from "../demo/store";
import type { Role, User } from "../demo/types";

export type Permission =
  | "rfq:write"
  | "analysis:review"
  | "engineering:approve"
  | "quote:write"
  | "masters:write"
  | "users:manage"
  | "org:manage"
  | "audit:view"
  | "platform:admin";

const ROLE_PERMISSIONS: Record<Role, Permission[]> = {
  platform_admin: ["platform:admin", "audit:view"],
  org_owner: ["rfq:write", "analysis:review", "engineering:approve", "quote:write", "masters:write", "users:manage", "org:manage", "audit:view"],
  org_admin: ["rfq:write", "quote:write", "masters:write", "users:manage", "org:manage", "audit:view"],
  engineer: ["rfq:write", "analysis:review", "engineering:approve", "quote:write"],
  estimator: ["rfq:write", "quote:write"],
  viewer: [],
};

export const ROLE_LABELS: Record<Role, string> = {
  platform_admin: "Platform admin",
  org_owner: "Owner",
  org_admin: "Admin",
  engineer: "Engineer",
  estimator: "Estimator",
  viewer: "Viewer",
};

const SESSION_KEY = "specruby.demo.session";

interface AuthValue {
  user: User | null;
  can: (permission: Permission) => boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (input: Parameters<typeof service.registerWorkspace>[0]) => Promise<User>;
  logout: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

function restoreSession(): User | null {
  const id = localStorage.getItem(SESSION_KEY);
  if (!id) return null;
  const user = getDb().users.find((u) => u.id === id && u.status === "active") ?? null;
  if (user) setActor(user.full_name);
  return user;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(restoreSession);
  const queryClient = useQueryClient();

  const start = useCallback((u: User) => {
    localStorage.setItem(SESSION_KEY, u.id);
    setActor(u.full_name);
    queryClient.clear();
    setUser(u);
    return u;
  }, [queryClient]);

  const value = useMemo<AuthValue>(
    () => ({
      user,
      can: (permission) => (user ? ROLE_PERMISSIONS[user.role].includes(permission) : false),
      login: async (email, password) => start(await service.authenticate(email, password)),
      register: async (input) => start(await service.registerWorkspace(input)),
      logout: () => {
        localStorage.removeItem(SESSION_KEY);
        setActor("System");
        queryClient.clear();
        setUser(null);
      },
    }),
    [user, start, queryClient],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

/** The signed-in user. Only call inside routes guarded by RequireAuth. */
export function useUser(): User {
  const { user } = useAuth();
  if (!user) throw new Error("No signed-in user");
  return user;
}
