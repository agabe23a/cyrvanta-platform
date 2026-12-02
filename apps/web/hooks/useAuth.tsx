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
  setSession: (token: string) => Promise<void>;
  selectWorkspace: (wsId: string) => void;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
  provisionQuickDemo: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);
const TOKEN_STORAGE_KEY = "cyrvanta_access_token";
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
    if (!saved) {
      setLoading(false);
      return;
    }
    loadSession(saved)
      .catch(() => {
        localStorage.removeItem(TOKEN_STORAGE_KEY);
        setToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, [loadSession]);

  const markStartupDone = useCallback(() => {
    setStartupDone(true);
    if (typeof window !== "undefined") sessionStorage.setItem(STARTUP_KEY, "1");
  }, []);

  const setSession = useCallback(
    async (accessToken: string) => {
      if (typeof window !== "undefined") localStorage.setItem(TOKEN_STORAGE_KEY, accessToken);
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
    if (typeof window !== "undefined") localStorage.removeItem(TOKEN_STORAGE_KEY);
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
    await setSession(loginRes.access_token);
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
