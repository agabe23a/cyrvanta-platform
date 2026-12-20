/**
 * Typed HTTP client for the CYRVANTA V2 FastAPI Backend (/api/v1).
 * Never embeds provider API keys or broker secrets in client bundles.
 */

import { pushToast } from "@/components/common/ToastProvider";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ?? "http://127.0.0.1:8000";

export interface ApiErrorShape {
  detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>;
  error?: { code?: string; message?: string };
}

let _refreshInFlight: Promise<string | null> | null = null;

function getCsrfCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split(";")
    .map((p) => p.trim())
    .find((p) => p.startsWith("cyrvanta_csrf_token="));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

async function tryRefreshAccessToken(): Promise<string | null> {
  if (typeof window === "undefined") return null;
  if (_refreshInFlight) return _refreshInFlight;
  const refreshTok = localStorage.getItem("cyrvanta_refresh_token");
  const csrf = getCsrfCookie();
  if (!refreshTok && !csrf) return null;

  _refreshInFlight = (async () => {
    try {
      const rr = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          ...(csrf ? { "X-CSRF-Token": csrf } : {}),
        },
        body: JSON.stringify(refreshTok ? { refresh_token: refreshTok } : {}),
        cache: "no-store",
      });
      if (!rr.ok) {
        localStorage.removeItem("cyrvanta_access_token");
        localStorage.removeItem("cyrvanta_refresh_token");
        return null;
      }
      const data = (await rr.json()) as { access_token?: string; refresh_token?: string };
      if (!data.access_token) return null;
      localStorage.setItem("cyrvanta_access_token", data.access_token);
      if (data.refresh_token) localStorage.setItem("cyrvanta_refresh_token", data.refresh_token);
      window.dispatchEvent(new CustomEvent("cyrvanta:session-refreshed", { detail: data.access_token }));
      return data.access_token;
    } catch {
      return null;
    } finally {
      _refreshInFlight = null;
    }
  })();

  return _refreshInFlight;
}

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit & { token?: string | null; silent?: boolean } = {},
): Promise<T> {
  const { token, headers, silent, ...rest } = options;
  const executeFetch = (bearer: string | null | undefined) =>
    fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(bearer ? { Authorization: `Bearer ${bearer}` } : {}),
        ...(headers ?? {}),
      },
      cache: "no-store",
    });

  let res: Response;
  try {
    res = await executeFetch(token);
  } catch (networkErr: any) {
    const netMsg = networkErr?.message || "Unable to reach CYRVANTA backend API.";
    if (!silent && typeof window !== "undefined") {
      pushToast({ kind: "error", title: "Connection Error", message: netMsg });
    }
    throw new Error(netMsg);
  }

  if (res.status === 401 && token && !path.startsWith("/api/v1/auth/")) {
    const freshToken = await tryRefreshAccessToken();
    if (freshToken) {
      res = await executeFetch(freshToken);
    }
  }

  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as ApiErrorShape;
      if (Array.isArray(body.detail)) {
        msg = body.detail
          .map((d) => `${Array.isArray(d.loc) ? `${d.loc.slice(-1)[0]}: ` : ""}${d.msg || "invalid value"}`)
          .join("; ");
      } else {
        msg = body.detail || body.error?.message || msg;
      }
    } catch {
      const txt = await res.text();
      if (txt) msg = txt;
    }
    if (!silent && typeof window !== "undefined") {
      pushToast({
        kind: res.status === 400 || res.status === 422 ? "warning" : "error",
        title: res.status === 400 || res.status === 422 ? "Action Not Applied" : `Request Failed (${res.status})`,
        message: msg,
      });
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  email_verified: boolean;
  account_status: string;
  country_code: string;
  kyc_status: string;
  mfa_enabled: boolean;
  created_at: string;
}

export interface WorkspaceItem {
  id: string;
  name: string;
  owner_id: string;
  autonomy_mode: "manual" | "assisted" | "autonomous";
  trading_environment: "demo" | "live";
  subscription_tier: string;
  subscription_status: string;
  trial_ends_at?: string | null;
}

export const cyrvantaApi = {
  health: () => apiFetch<{ status: string; version: string; trading_environment: string }>("/health", { silent: true }),
  readiness: () =>
    apiFetch<{ status: string; database: string; broker_adapter: string; live_trading_allowed: boolean }>(
      "/health/ready",
      { silent: true },
    ),
  policies: () => apiFetch<any>("/api/v1/policies"),
  policyDocument: (policyKey: string) =>
    apiFetch<{
      policy_key: string;
      title: string;
      version: string;
      status: string;
      doc_path: string;
      word_count: number;
      content_markdown: string;
    }>(`/api/v1/policies/${encodeURIComponent(policyKey)}`),
  publicCalculatePosition: (body: {
    symbol?: string;
    equity_usd: number;
    risk_pct?: number;
    stop_loss_pips?: number;
    take_profit_pips?: number;
    account_lot_mode?: string;
    adaptive_micro_sizing?: boolean;
    leverage?: number;
  }) =>
    apiFetch<any>("/api/v1/calculator/position-size", {
      method: "POST",
      body: JSON.stringify(body),
      silent: true,
    }),
  subscriptionPlans: () => apiFetch<{ billing_active: boolean; plans: any[] }>("/api/v1/subscriptions/plans"),

  // IAM & Auth
  register: (body: {
    email: string;
    full_name: string;
    password: string;
    workspace_name?: string;
    country_code?: string;
    age?: number;
    accept_required_policies?: boolean;
  }) => apiFetch<any>("/api/v1/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body: { email: string; password: string; mfa_code?: string; device_label?: string }) =>
    apiFetch<{ access_token: string; refresh_token: string; session_id?: string }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  logout: (token: string) => apiFetch("/api/v1/auth/logout", { method: "POST", token }),
  me: (token: string) => apiFetch<UserProfile>("/api/v1/auth/me", { token }),
  verifyEmail: (tokenStr: string) =>
    apiFetch("/api/v1/auth/verify-email", { method: "POST", body: JSON.stringify({ token: tokenStr }) }),
  mfaSetup: (token: string) => apiFetch<any>("/api/v1/auth/mfa/setup", { method: "POST", token }),
  mfaEnable: (token: string, code: string) =>
    apiFetch<any>("/api/v1/auth/mfa/enable", { method: "POST", token, body: JSON.stringify({ code }) }),
  mfaDisable: (token: string, code: string) =>
    apiFetch<any>("/api/v1/auth/mfa/disable", { method: "POST", token, body: JSON.stringify({ code }) }),
  listSessions: (token: string) => apiFetch<any[]>("/api/v1/auth/sessions", { token }),
  revokeSession: (token: string, sessionId: string) =>
    apiFetch(`/api/v1/auth/sessions/${sessionId}/revoke`, { method: "POST", token }),
  deleteAccount: (token: string) => apiFetch("/api/v1/auth/account", { method: "DELETE", token }),
  workspaces: (token: string) => apiFetch<WorkspaceItem[]>("/api/v1/workspaces", { token }),
  createWorkspace: (
    token: string,
    body: { name: string; autonomy_mode?: "manual" | "assisted" | "autonomous"; trading_environment?: "demo" | "live" },
  ) =>
    apiFetch<WorkspaceItem>("/api/v1/workspaces", {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  updateWorkspaceEnvironment: (
    token: string,
    wsId: string,
    tradingEnvironment: "demo" | "live",
    confirmLiveCapitalRisk = false,
  ) =>
    apiFetch<WorkspaceItem>(`/api/v1/workspaces/${wsId}/environment`, {
      method: "PUT",
      token,
      body: JSON.stringify({
        trading_environment: tradingEnvironment,
        confirm_live_capital_risk: confirmLiveCapitalRisk,
      }),
    }),
  getSubscription: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/subscription`, { token }),
  changeSubscription: (token: string, wsId: string, tierId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/subscription/change`, {
      method: "POST",
      token,
      body: JSON.stringify({ tier_id: tierId }),
    }),
  listBrokers: (token: string, wsId: string) =>
    apiFetch<any[]>(`/api/v1/workspaces/${wsId}/brokers`, { token }),
  addBroker: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/brokers`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  testBroker: (token: string, wsId: string, connId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/brokers/${connId}/test`, {
      method: "POST",
      token,
    }),
  activateBroker: (token: string, wsId: string, connId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/brokers/${connId}/activate`, {
      method: "PUT",
      token,
    }),
  deleteBroker: (token: string, wsId: string, connId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/brokers/${connId}`, {
      method: "DELETE",
      token,
    }),

  // Trading & Risk
  tradingStatus: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/status`, { token }),
  updateMode: (token: string, wsId: string, mode: string, authorizedStrategies: string[] = []) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/mode`, {
      method: "PUT",
      token,
      body: JSON.stringify({ autonomy_mode: mode, authorized_strategies: authorizedStrategies }),
    }),
  updateDemoCapital: (token: string, wsId: string, balanceUsd: number, adaptive = true) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/demo-capital`, {
      method: "PUT",
      token,
      body: JSON.stringify({ balance_usd: balanceUsd, adaptive_micro_sizing: adaptive }),
    }),
  intelligence: (token: string, wsId: string, symbol = "EURUSD") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/intelligence?symbol=${symbol}`, { token }),
  previewOrder: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/orders/preview`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  submitOrder: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/orders`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  closePosition: (token: string, wsId: string, positionId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/positions/${positionId}/close`, {
      method: "POST",
      token,
    }),
  modifyPosition: (
    token: string,
    wsId: string,
    positionId: string,
    body: { stop_loss?: number; take_profit?: number; trailing_stop?: boolean },
  ) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/positions/${positionId}`, {
      method: "PUT",
      token,
      body: JSON.stringify(body),
    }),
  botStatus: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/bot/status`, { token }),
  updateBotConfig: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/bot/config`, {
      method: "PUT",
      token,
      body: JSON.stringify(body),
    }),
  runBotCycle: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/bot/cycle`, { method: "POST", token }),
  listProposals: (token: string, wsId: string, onlyPending = false) =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/trading/proposals${onlyPending ? "?only_pending=true" : ""}`,
      { token },
    ),
  approveProposal: (token: string, wsId: string, proposalId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/proposals/${proposalId}/approve`, {
      method: "POST",
      token,
    }),
  rejectProposal: (token: string, wsId: string, proposalId: string, reason = "Rejected by trader") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/proposals/${proposalId}/reject`, {
      method: "POST",
      token,
      body: JSON.stringify({ reason }),
    }),
  workspaceCalculatePosition: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/calculator`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  listAlerts: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/alerts`, { token }),
  createAlert: (
    token: string,
    wsId: string,
    body: { symbol: string; condition: string; threshold: number; note?: string },
  ) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/alerts`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  deleteAlert: (token: string, wsId: string, alertId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/alerts/${alertId}`, {
      method: "DELETE",
      token,
    }),
  evaluateAlerts: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/alerts/evaluate`, { method: "POST", token }),
  reconcile: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/reconcile`, { method: "POST", token }),

  riskStatus: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/status`, { token }),
  updateRiskLimits: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/limits`, {
      method: "PUT",
      token,
      body: JSON.stringify(body),
    }),
  emergencyStop: (token: string, wsId: string, reason: string, flatten = true) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/emergency-stop`, {
      method: "POST",
      token,
      body: JSON.stringify({ reason, flatten_positions: flatten }),
    }),
  resetHalt: (token: string, wsId: string, reenable: boolean, acknowledgment: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/reset-halt`, {
      method: "POST",
      token,
      body: JSON.stringify({ reenable_new_trades: reenable, acknowledgment }),
    }),
  disableNewTrades: (token: string, wsId: string, disabled: boolean) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/disable-new-trades`, {
      method: "POST",
      token,
      body: JSON.stringify({ disabled }),
    }),

  // Radar & Global Markets
  radarScan: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/radar/scan`, { token }),
  radarAction: (token: string, wsId: string, action: "start" | "pause" | "resume") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/radar/${action}`, { method: "POST", token }),
  radarConfig: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/radar/config`, {
      method: "PUT",
      token,
      body: JSON.stringify(body),
    }),
  instruments: (token: string, wsId: string, category?: string) =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/markets/instruments${category ? `?category=${category}` : ""}`,
      { token },
    ),
  toggleInstrument: (token: string, wsId: string, symbol: string, enabled: boolean) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/markets/instruments/${symbol}/toggle`, {
      method: "PUT",
      token,
      body: JSON.stringify({ enabled }),
    }),
  watchlists: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/markets/watchlists`, { token }),
  addToWatchlist: (token: string, wsId: string, name: string, symbol: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/markets/watchlists/${name}/add/${symbol}`, {
      method: "POST",
      token,
    }),
  sessions: (token: string, wsId: string, tz = "UTC") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/markets/sessions?timezone_name=${encodeURIComponent(tz)}`, {
      token,
    }),
  currencyStrength: (token: string, wsId: string, lookback = 24) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/markets/currency-strength?lookback_bars=${lookback}`, {
      token,
    }),
  heatmap: (token: string, wsId: string, group = "majors") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/markets/heatmap?group=${group}`, { token }),
  correlations: (token: string, wsId: string, group = "majors") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/markets/correlations?group=${group}`, { token }),
  liquidity: (token: string, wsId: string, group = "majors") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/markets/liquidity?group=${group}`, { token }),
  bars: (token: string, wsId: string, symbol = "EURUSD", timeframe = "M15", limit = 90) =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/markets/bars/${symbol}?timeframe=${timeframe}&limit=${limit}`,
      { token },
    ),

  // Calendar, News, AI Analyst, Observatory
  calendar: (
    token: string,
    wsId: string,
    params: { horizon?: string; timezone_name?: string; currency?: string; impact?: string } = {},
  ) => {
    const qs = new URLSearchParams();
    if (params.horizon) qs.set("horizon", params.horizon);
    if (params.timezone_name) qs.set("timezone_name", params.timezone_name);
    if (params.currency) qs.set("currency", params.currency);
    if (params.impact) qs.set("impact", params.impact);
    return apiFetch<any>(`/api/v1/workspaces/${wsId}/calendar?${qs.toString()}`, { token });
  },
  updateBlackout: (token: string, wsId: string, enabled: boolean, pre: number, post: number) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/calendar/blackout`, {
      method: "PUT",
      token,
      body: JSON.stringify({ enabled, pre_event_minutes: pre, post_event_minutes: post }),
    }),
  news: (token: string, wsId: string, currency?: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/news${currency ? `?currency=${currency}` : ""}`, { token }),
  analystQuery: (token: string, wsId: string, question: string, symbol = "EURUSD") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/analyst/query`, {
      method: "POST",
      token,
      body: JSON.stringify({ question, symbol }),
    }),
  observatory: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/observatory`, { token }),

  // Strategies, Arena, Simulation, Analytics & Audit
  strategies: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/strategies`, { token }),
  toggleStrategy: (token: string, wsId: string, sid: string, enabled: boolean) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/strategies/${sid}/toggle`, {
      method: "PUT",
      token,
      body: JSON.stringify({ enabled }),
    }),
  runArena: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/strategies/arena/run`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  runSimulation: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/strategies/simulation/run`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  analyticsSummary: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/analytics/summary`, { token }),
  analyticsJournal: (token: string, wsId: string, query = "") =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/analytics/journal${query ? `?query=${encodeURIComponent(query)}` : ""}`,
      { token },
    ),
  auditDecisions: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/audit/decisions`, { token }),
  downloadExport: async (token: string, wsId: string, kind: "journal_csv" | "audit_json") => {
    const endpoint =
      kind === "journal_csv"
        ? `/api/v1/workspaces/${wsId}/analytics/export.csv`
        : `/api/v1/workspaces/${wsId}/audit/export.json`;
    const res = await fetch(`${API_BASE_URL}${endpoint}`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`Export failed (${res.status})`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = kind === "journal_csv" ? "cyrvanta_trade_journal.csv" : "cyrvanta_audit_trail.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  // Real Multi-Provider Data, FX Converter, FRED, Quant Engines & Background Worker
  refreshToken: (refreshToken: string) =>
    apiFetch<{ access_token: string; refresh_token: string; session_id?: string }>("/api/v1/auth/refresh", {
      method: "POST",
      body: JSON.stringify({ refresh_token: refreshToken }),
    }),
  fxRates: (base = "USD") => apiFetch<any>(`/api/v1/fx/rates?base=${encodeURIComponent(base)}`),
  fxConvert: (amount: number, fromCcy: string, toCcy: string) =>
    apiFetch<any>(
      `/api/v1/fx/convert?amount=${encodeURIComponent(String(amount))}&from_ccy=${encodeURIComponent(fromCcy)}&to_ccy=${encodeURIComponent(toCcy)}`,
    ),
  providersStatus: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/providers/status`, { token }),
  liveQuoteFailover: (token: string, wsId: string, symbol: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/market-data/live-quote/${encodeURIComponent(symbol)}`, {
      token,
      silent: true,
    }),
  fredMacro: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/macro/fred`, { token, silent: true }),
  strategyPassport: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/passport`, { token }),
  verifyPassport: (passportId: string) =>
    apiFetch<any>(`/api/v1/passport/verify/${encodeURIComponent(passportId)}`),
  metaAllocation: (token: string, wsId: string, symbol = "EURUSD") =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/strategies/meta-allocation?symbol=${encodeURIComponent(symbol)}`,
      { token },
    ),
  runMonteCarlo: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/strategies/monte-carlo`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  runWalkForward: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/backtests/walk-forward`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  devilsAdvocate: (
    token: string,
    wsId: string,
    body: { symbol: string; side: string; stop_loss: number; take_profit: number },
  ) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/devils-advocate`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  listGuardrails: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/guardrails`, { token }),
  createGuardrail: (token: string, wsId: string, rawText: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/guardrails`, {
      method: "POST",
      token,
      body: JSON.stringify({ raw_text: rawText }),
    }),
  deleteGuardrail: (token: string, wsId: string, ruleId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/guardrails/${ruleId}`, {
      method: "DELETE",
      token,
    }),
  workerStatus: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/worker/status`, { token }),
  triggerWorkerTick: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/worker/tick`, { method: "POST", token }),
  listNotificationChannels: (token: string, wsId: string) =>
    apiFetch<any[]>(`/api/v1/workspaces/${wsId}/notifications/channels`, { token }),
  addNotificationChannel: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/notifications/channels`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  testNotificationChannel: (token: string, wsId: string, channelId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/notifications/channels/${channelId}/test`, {
      method: "POST",
      token,
    }),
  deleteNotificationChannel: (token: string, wsId: string, channelId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/notifications/channels/${channelId}`, {
      method: "DELETE",
      token,
    }),
  workspaceWsUrl: (wsId: string, token: string) => {
    const wsBase = API_BASE_URL.replace(/^http/i, "ws");
    return `${wsBase}/api/v1/ws/${encodeURIComponent(wsId)}?token=${encodeURIComponent(token)}`;
  },

  // Google OAuth 2.0, Top Brokers Directory, Broker X-Ray, Correlation Shield, Prop Shield, Autopsy, Webhooks & Launch Gate
  googleOauthStatus: () => apiFetch<any>("/api/v1/auth/oauth/google/status"),
  googleOauthStart: () => apiFetch<{ authorization_url: string; state: string }>("/api/v1/auth/oauth/google/start"),
  brokersDirectory: () => apiFetch<{ count: number; brokers: any[] }>("/api/v1/brokers/directory"),
  importBrokerSymbols: (token: string, wsId: string, connectionId: string, suffixOverride?: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/brokers/${connectionId}/import-symbols`, {
      method: "POST",
      token,
      body: JSON.stringify({ suffix_override: suffixOverride || null, enable_all: true }),
    }),
  brokerXRay: (token: string, wsId: string, symbol = "EURUSD") =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/brokers/xray?symbol=${encodeURIComponent(symbol)}`, { token }),
  correlationShield: (token: string, wsId: string, body: any = {}) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/correlation-shield`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  tradeAutopsy: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/analytics/autopsy`, { token }),
  propFirmShield: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/prop-shield`, { token }),
  applyPropFirmShield: (token: string, wsId: string, profileId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/prop-shield`, {
      method: "POST",
      token,
      body: JSON.stringify({ profile_id: profileId }),
    }),
  radarOneClickOrder: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/radar/one-click-order`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  tradingViewWebhookConfig: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/webhooks/tradingview/config`, { token }),
  runTickReplay: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/backtests/tick-replay`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  systemReadiness: () => apiFetch<any>("/api/v1/system/readiness"),

  // Multi-Timeframe Voting, Adaptive Learner, Tap-to-Trade, Specialist Desks & Loss-Streak Reset
  votingEvaluate: (token: string, wsId: string, symbol = "EURUSD", enforceMarketHours = false) =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/voting/evaluate?symbol=${encodeURIComponent(symbol)}&enforce_market_hours=${enforceMarketHours}`,
      { token },
    ),
  learnerStatus: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/learner`, { token }),
  learnerToggle: (token: string, wsId: string, enabled: boolean) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/learner/toggle`, {
      method: "PUT",
      token,
      body: JSON.stringify({ enabled }),
    }),
  learnerUnbench: (token: string, wsId: string, symbol: string, strategyId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/learner/unbench`, {
      method: "POST",
      token,
      body: JSON.stringify({ symbol, strategy_id: strategyId }),
    }),
  tapParse: (token: string, wsId: string, textOrLink: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/tap-to-trade/parse`, {
      method: "POST",
      token,
      body: JSON.stringify({ text_or_link: textOrLink }),
    }),
  tapBuild: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/tap-to-trade/build`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  tapExecute: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/tap-to-trade/execute`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  desksEvaluate: (token: string, wsId: string, symbol = "EURUSD") =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/desks/evaluate?symbol=${encodeURIComponent(symbol)}`,
      { token },
    ),
  deskResume: (token: string, wsId: string, deskId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/desks/${encodeURIComponent(deskId)}/resume`, {
      method: "POST",
      token,
    }),
  resetLossStreak: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/loss-streak/reset`, { method: "POST", token }),
  requestPasswordReset: (email: string) =>
    apiFetch<any>("/api/v1/auth/password-reset/request", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  confirmPasswordReset: (tokenStr: string, newPassword: string) =>
    apiFetch<any>("/api/v1/auth/password-reset/confirm", {
      method: "POST",
      body: JSON.stringify({ token: tokenStr, new_password: newPassword }),
    }),
  shadowPlaybook: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/shadow-playbook`, { token }),
  recordSkippedAPlus: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/shadow-playbook/skipped-a-plus`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  hybridCopilot: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/hybrid-copilot`, { token }),
  updateHybridCopilot: (token: string, wsId: string, patch: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/hybrid-copilot/config`, {
      method: "PUT",
      token,
      body: JSON.stringify(patch),
    }),
  upsertPropFollower: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/hybrid-copilot/followers`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  deletePropFollower: (token: string, wsId: string, accountId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/hybrid-copilot/followers/${encodeURIComponent(accountId)}`, {
      method: "DELETE",
      token,
    }),
  planPropCopy: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/hybrid-copilot/plan-copy`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  listScalpBursts: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/scalp-bursts`, { token }),
  executeScalpBurst: (token: string, wsId: string, body: any) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/scalp-burst/execute`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  cutScalpBurstNow: (token: string, wsId: string, burstId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/scalp-burst/${encodeURIComponent(burstId)}/cut-now`, {
      method: "POST",
      token,
    }),
  mt5ConnectorScript: (platform: "windows_bat" | "windows_ps1" = "windows_bat") =>
    apiFetch<{ platform: string; filename: string; content: string; instructions: string }>(
      `/api/v1/brokers/mt5-connector-script?platform=${encodeURIComponent(platform)}`,
    ),
  resendVerification: (token: string) =>
    apiFetch<{ email_verified: boolean; sent: boolean; message?: string; dev_verification_token?: string }>(
      "/api/v1/auth/resend-verification",
      { method: "POST", token },
    ),
  adoptExternalPositions: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/reconcile/adopt`, { method: "POST", token }),
  syncClosedBrokerTrades: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/positions/sync-closed`, { method: "POST", token }),
  pendingOrders: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/orders/pending`, { token }),
  cancelPendingOrders: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/orders/pending`, { method: "DELETE", token }),
  propFirmTracker: (token: string, wsId: string, profileId?: string) =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/risk/prop-tracker${
        profileId ? `?profile_id=${encodeURIComponent(profileId)}` : ""
      }`,
      { token },
    ),
  macroShockScenarios: (token: string, wsId: string) =>
    apiFetch<{ scenarios: any[] }>(`/api/v1/workspaces/${wsId}/risk/macro-shock/scenarios`, { token }),
  simulateMacroShock: (token: string, wsId: string, body: { scenario_id?: string; custom_shocks?: Record<string, number> }) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/risk/macro-shock`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  sessionShield: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/execution/session-shield`, { token }),
  updateSessionShield: (token: string, wsId: string, patch: Record<string, unknown>) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/execution/session-shield`, {
      method: "PUT",
      token,
      body: JSON.stringify(patch),
    }),
  tradeExecutionReplay: (token: string, wsId: string, tradeId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/analytics/trade-replay/${encodeURIComponent(tradeId)}`, {
      token,
    }),
  newsSpikeAnalysis: (
    token: string,
    wsId: string,
    symbol = "EURUSD",
    includeRadar = true,
    timeframe = "M15",
  ) =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/news/spike-analysis?symbol=${encodeURIComponent(symbol)}&include_radar=${includeRadar ? "true" : "false"}&timeframe=${encodeURIComponent(timeframe)}`,
      { token },
    ),
  newsSpikeAnalyzeCustom: (
    token: string,
    wsId: string,
    body: {
      symbol: string;
      headline: string;
      currency?: string;
      actual?: string;
      consensus?: string;
      previous?: string;
      impact?: "low" | "medium" | "high";
      timeframe?: string;
      include_radar?: boolean;
    },
  ) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/news/spike-analyze`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  runHistorical5Y: (token: string, wsId: string, body: Record<string, unknown>) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/backtests/historical-5y`, {
      method: "POST",
      token,
      body: JSON.stringify(body),
    }),
  twoWeekAudit: (token: string, wsId: string, windowDays = 14, environment = "all") =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/analytics/two-week-audit?window_days=${windowDays}&environment=${encodeURIComponent(environment)}`,
      { token },
    ),
  downloadAuditBundle: async (token: string, wsId: string) => {
    const res = await fetch(`${API_BASE_URL}/api/v1/workspaces/${wsId}/analytics/audit-export`, {
      headers: { Authorization: `Bearer ${token}` },
      credentials: "include",
    });
    if (!res.ok) throw new Error(`Audit export failed (${res.status})`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `cyrvanta_audit_bundle_${wsId.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  },
  applyTradingStyle: (
    token: string,
    wsId: string,
    style: "normal_trading" | "realistic_scalper",
    accountBalanceHintUsd?: number,
  ) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/trading/style`, {
      method: "POST",
      token,
      body: JSON.stringify({
        style,
        account_balance_hint_usd: accountBalanceHintUsd ?? null,
      }),
    }),
  executionMicrostructure: (
    token: string,
    wsId: string,
    symbol = "EURUSD",
    lots = 0.05,
    side = "buy",
  ) =>
    apiFetch<any>(
      `/api/v1/workspaces/${wsId}/execution/microstructure?symbol=${encodeURIComponent(symbol)}&lots=${encodeURIComponent(String(lots))}&side=${encodeURIComponent(side)}`,
      { token, silent: true },
    ),
  postTradeTca: (token: string, wsId: string) =>
    apiFetch<any>(`/api/v1/workspaces/${wsId}/analytics/tca`, { token }),
};
