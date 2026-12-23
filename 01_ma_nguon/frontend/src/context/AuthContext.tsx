import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  apiRequest,
  broadcastAuthLogin,
  broadcastAuthLogout,
  subscribeAuthInvalidated,
  subscribeAuthLoginSync,
} from "@/services/api/httpClient";
import type { AuthUser } from "@/types/api";

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  login: (username: string, password: string, rememberMe?: boolean) => Promise<AuthUser>;
  logout: (allSessions?: boolean) => Promise<void>;
  refreshUser: () => Promise<AuthUser | null>;
  hasPermission: (perm: string) => boolean;
  hasAnyPermission: (perms: string[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  const loadMe = useCallback(async (): Promise<AuthUser | null> => {
    try {
      // apiRequest transparently refreshes expired access cookies on /auth/me
      const res = await apiRequest<AuthUser>("/auth/me");
      setUser(res.data);
      return res.data;
    } catch {
      setUser(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMe();
  }, [loadMe]);

  // Immediately drop ghost authenticated UI when token refresh fails or another tab logs out
  useEffect(() => {
    const unsubInvalid = subscribeAuthInvalidated(() => {
      setUser(null);
      setLoading(false);
    });
    const unsubLogin = subscribeAuthLoginSync(() => {
      void loadMe();
    });
    return () => {
      unsubInvalid();
      unsubLogin();
    };
  }, [loadMe]);

  const login = useCallback(async (username: string, password: string, rememberMe = false): Promise<AuthUser> => {
    const res = await apiRequest<{
      user: AuthUser;
    }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({
        username,
        password,
        remember_me: rememberMe,
      }),
    });
    setUser(res.data.user);
    broadcastAuthLogin();
    return res.data.user;
  }, []);

  const logout = useCallback(async (allSessions = false) => {
    try {
      if (allSessions) {
        await apiRequest("/auth/logout-all", {
          method: "POST",
          body: JSON.stringify({}),
        });
      } else {
        await apiRequest("/auth/logout", {
          method: "POST",
          body: JSON.stringify({}),
        });
      }
    } catch {
      // ignore logout error
    } finally {
      broadcastAuthLogout();
      setUser(null);
    }
  }, []);

  const refreshUser = useCallback(async (): Promise<AuthUser | null> => {
    return loadMe();
  }, [loadMe]);

  const hasPermission = useCallback(
    (perm: string) => Boolean(user?.permissions?.includes(perm)),
    [user]
  );

  const hasAnyPermission = useCallback(
    (perms: string[]) => perms.some((p) => user?.permissions?.includes(p)),
    [user]
  );

  return (
    <AuthContext.Provider
      value={{ user, loading, login, logout, refreshUser, hasPermission, hasAnyPermission }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
