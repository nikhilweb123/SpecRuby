/** Session state backed by the real API (JWT access token in memory + httpOnly refresh cookie). */
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { setActor } from "../demo/store";
import type { Role } from "../demo/types";
import { hasSessionHint, refreshSession, setSessionLostHandler } from "../lib/api";
import { type Me, type Organization, authApi } from "../lib/backend";

export type Permission =
  | "rfq:read"
  | "rfq:write"
  | "analysis:review"
  | "engineering:approve"
  | "quote:write"
  | "masters:write"
  | "users:manage"
  | "org:manage"
  | "audit:view"
  | "platform:admin";

export const ROLE_LABELS: Record<Role, string> = {
  platform_admin: "Platform admin",
  org_owner: "Owner",
  org_admin: "Admin",
  engineer: "Engineer",
  estimator: "Estimator",
  viewer: "Viewer",
};

export interface SessionUser {
  id: string;
  email: string;
  full_name: string;
  role: Role;
}

interface AuthValue {
  status: "loading" | "ready";
  user: SessionUser | null;
  organization: Organization | null;
  memberships: Me["memberships"];
  can: (permission: Permission) => boolean;
  login: (email: string, password: string) => Promise<SessionUser>;
  register: (input: Parameters<typeof authApi.register>[0]) => Promise<SessionUser>;
  /** Re-read /auth/me (after accepting an invitation, switching organisation, or changing org settings). */
  reload: () => Promise<SessionUser | null>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

function toUser(me: Me): SessionUser {
  const role: Role = me.role ?? (me.user.is_platform_admin ? "platform_admin" : "viewer");
  return { id: me.user.id, email: me.user.email, full_name: me.user.full_name, role };
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [status, setStatus] = useState<"loading" | "ready">("loading");
  const queryClient = useQueryClient();

  const apply = useCallback(
    (next: Me | null) => {
      setMe(next);
      setActor(next ? next.user.full_name : "System");
      return next ? toUser(next) : null;
    },
    [],
  );

  const reload = useCallback(async () => apply(await authApi.me()), [apply]);

  useEffect(() => {
    let cancelled = false;
    // Restore a session from the refresh cookie on page load.
    (async () => {
      try {
        if (hasSessionHint() && (await refreshSession())) {
          const current = await authApi.me();
          if (!cancelled) apply(current);
        }
      } catch {
        if (!cancelled) apply(null);
      } finally {
        if (!cancelled) setStatus("ready");
      }
    })();
    setSessionLostHandler(() => {
      queryClient.clear();
      apply(null);
    });
    return () => {
      cancelled = true;
      setSessionLostHandler(null);
    };
  }, [apply, queryClient]);

  const value = useMemo<AuthValue>(() => {
    const isPlatform = Boolean(me?.user.is_platform_admin);
    return {
      status,
      user: me ? toUser(me) : null,
      organization: me?.organization ?? null,
      memberships: me?.memberships ?? [],
      can: (permission) => (permission === "platform:admin" ? isPlatform : Boolean(me?.permissions.includes(permission))),
      login: async (email, password) => {
        await authApi.login(email, password);
        queryClient.clear();
        return (await reload())!;
      },
      register: async (input) => {
        await authApi.register(input);
        queryClient.clear();
        return (await reload())!;
      },
      reload,
      logout: async () => {
        await authApi.logout().catch(() => undefined);
        queryClient.clear();
        apply(null);
      },
    };
  }, [me, status, queryClient, reload, apply]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

/** The signed-in user. Only call inside routes guarded by the app shell. */
export function useUser(): SessionUser {
  const { user } = useAuth();
  if (!user) throw new Error("No signed-in user");
  return user;
}
