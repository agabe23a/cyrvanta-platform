"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { cyrvantaApi, type UserProfile, type WorkspaceItem } from "@/services/apiClient";

interface AuthState {
  token: string | null;
  user: UserProfile | null;
  workspaces: WorkspaceItem[];
  activeWorkspace: WorkspaceItem | null;
  loading: boolean;
  startupDone: boolean;
  markStartupDone: () => void;
  setSession: (token: string, refreshToken?: string | null) => Promise<void>;
  selectWorkspace: (wsId: string) => void;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
  provisionQuickDemo: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);
const TOKEN_STORAGE_KEY = "cyrvanta_access_token";
const REFRESH_STORAGE_KEY = "cyrvanta_refresh_token";
const STARTUP_KEY = "cyrvanta_startup_seen";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [startupDone, setStartupDone] = useState(false);

  const loadSession = useCallback(async (accessToken: string) => {
    const [me, wsList] = await Promise.all([
      cyrvantaApi.me(accessToken),
      cyrvantaApi.workspaces(accessToken),
    ]);
    setToken(accessToken);
    setUser(me);
    setWorkspaces(wsList);
    setActiveWorkspace((prev) => wsList.find((w) => w.id === prev?.id) ?? wsList[0] ?? null);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (sessionStorage.getItem(STARTUP_KEY) === "1") {
      setStartupDone(true);
    }
    const saved = localStorage.getItem(TOKEN_STORAGE_KEY);
    const savedRefresh = localStorage.getItem(REFRESH_STORAGE_KEY);
    if (!saved && !savedRefresh) {
      setLoading(false);
      return;
    }
    const restore = async () => {
      if (saved) {
        try {
          await loadSession(saved);
          return;
        } catch {
          // Access token likely expired — attempt silent rotation via refresh token
        }
      }
      if (savedRefresh) {
        const rotated = await cyrvantaApi.refreshToken(savedRefresh);
        localStorage.setItem(TOKEN_STORAGE_KEY, rotated.access_token);
        if (rotated.refresh_token) {
          localStorage.setItem(REFRESH_STORAGE_KEY, rotated.refresh_token);
        }
        await loadSession(rotated.access_token);
        return;
      }
      throw new Error("Session expired");
    };
    restore()
      .catch(() => {
        localStorage.removeItem(TOKEN_STORAGE_KEY);
        localStorage.removeItem(REFRESH_STORAGE_KEY);
        setToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));

    const onStorageSync = (e: StorageEvent) => {
      if (e.key !== TOKEN_STORAGE_KEY) return;
      if (!e.newValue) {
        setToken(null);
        setUser(null);
        setWorkspaces([]);
        setActiveWorkspace(null);
        return;
      }
      loadSession(e.newValue).catch(() => {});
    };
    const onSessionRefreshed = (e: Event) => {
      const newTok = (e as CustomEvent<string>).detail;
      if (newTok) setToken(newTok);
    };
    window.addEventListener("storage", onStorageSync);
    window.addEventListener("cyrvanta:session-refreshed", onSessionRefreshed);
    return () => {
      window.removeEventListener("storage", onStorageSync);
      window.removeEventListener("cyrvanta:session-refreshed", onSessionRefreshed);
    };
  }, [loadSession]);

  const markStartupDone = useCallback(() => {
    setStartupDone(true);
    if (typeof window !== "undefined") sessionStorage.setItem(STARTUP_KEY, "1");
  }, []);

  const setSession = useCallback(
    async (accessToken: string, refreshToken?: string | null) => {
      if (typeof window !== "undefined") {
        localStorage.setItem(TOKEN_STORAGE_KEY, accessToken);
        if (refreshToken) localStorage.setItem(REFRESH_STORAGE_KEY, refreshToken);
      }
      await loadSession(accessToken);
    },
    [loadSession],
  );

  const selectWorkspace = useCallback(
    (wsId: string) => {
      const found = workspaces.find((w) => w.id === wsId);
      if (found) setActiveWorkspace(found);
    },
    [workspaces],
  );

  const logout = useCallback(async () => {
    if (token) {
      try {
        await cyrvantaApi.logout(token);
      } catch {
        // Session may already be expired
      }
    }
    if (typeof window !== "undefined") {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
      localStorage.removeItem(REFRESH_STORAGE_KEY);
    }
    setToken(null);
    setUser(null);
    setWorkspaces([]);
    setActiveWorkspace(null);
  }, [token]);

  const refreshProfile = useCallback(async () => {
    if (token) await loadSession(token);
  }, [token, loadSession]);

  const provisionQuickDemo = useCallback(async () => {
    const email = `demo_${Date.now().toString(36)}@cyrvanta.demo`;
    const password = "CyrvantaDemo!2026";
    await cyrvantaApi.register({
      email,
      full_name: "CYRVANTA Demo Desk",
      password,
      workspace_name: "Demo Trading Desk",
      age: 25,
      country_code: "US",
      accept_required_policies: true,
    });
    const loginRes = await cyrvantaApi.login({
      email,
      password,
      device_label: "CYRVANTA Web Demo Session",
    });
    await setSession(loginRes.access_token, loginRes.refresh_token);
  }, [setSession]);

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        workspaces,
        activeWorkspace,
        loading,
        startupDone,
        markStartupDone,
        setSession,
        selectWorkspace,
        logout,
        refreshProfile,
        provisionQuickDemo,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
