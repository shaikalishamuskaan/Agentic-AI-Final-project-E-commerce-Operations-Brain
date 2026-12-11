export type UserRole = "ADMIN" | "OPS_MANAGER" | "ANALYST";

export interface CurrentUser {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  is_active: boolean;
}

export interface ApiErrorShape {
  error?: { code?: string; message?: string };
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const apiBase = (import.meta.env.VITE_API_BASE_URL || "/api/v1").replace(/\/$/, "");
let accessToken: string | null = null;
let refreshPromise: Promise<string | null> | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

async function parseError(response: Response): Promise<ApiError> {
  let message = `Request failed (${response.status}).`;
  let code = "REQUEST_FAILED";
  try {
    const body = (await response.json()) as ApiErrorShape;
    message = body.error?.message || message;
    code = body.error?.code || code;
  } catch {
    // Keep a safe status-based message for plain-text proxy/server errors.
  }
  return new ApiError(message, response.status, code);
}

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = fetch(`${apiBase}/auth/refresh`, {
      method: "POST",
      credentials: "include",
    })
      .then(async (response) => {
        if (!response.ok) return null;
        const body = (await response.json()) as { access_token: string };
        accessToken = body.access_token;
        return accessToken;
      })
      .catch(() => null)
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
  allowRefresh = true,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (
    response.status === 401 &&
    allowRefresh &&
    path !== "/auth/login" &&
    path !== "/auth/refresh"
  ) {
    const refreshed = await refreshAccessToken();
    if (refreshed) return apiRequest<T>(path, init, false);
    accessToken = null;
    window.dispatchEvent(new Event("auth:expired"));
  }

  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function login(email: string, password: string): Promise<CurrentUser> {
  const result = await apiRequest<{ access_token: string }>(
    "/auth/login",
    { method: "POST", body: JSON.stringify({ email, password }) },
    false,
  );
  accessToken = result.access_token;
  return apiRequest<CurrentUser>("/auth/me", {}, false);
}

export async function restoreSession(): Promise<CurrentUser | null> {
  const token = await refreshAccessToken();
  if (!token) return null;
  try {
    return await apiRequest<CurrentUser>("/auth/me", {}, false);
  } catch {
    accessToken = null;
    return null;
  }
}

export async function logout(): Promise<void> {
  try {
    await apiRequest<void>("/auth/logout", { method: "POST" });
  } finally {
    accessToken = null;
  }
}

export interface DashboardSource {
  source_id: string;
  currency: string;
  source_timezone: string;
  total_orders: number;
  delivered_orders: number;
  cancelled_orders: number;
  delivered_item_gmv: string;
  average_order_value: string | null;
  cancellation_rate: string | null;
  metric_version: string;
}

export interface DashboardOverview {
  data_mode: string;
  simulation_run_id: string | null;
  business_timezone: string;
  period: {
    start_date: string | null;
    end_date_exclusive: string | null;
    basis: string;
  };
  coverage: string;
  sources: DashboardSource[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ConversationMessage {
  id: string;
  role: string;
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface InvestigationStatus {
  investigation_id: string;
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED";
  workflow_id: string;
  failure_category: string | null;
}

export interface InvestigationReport {
  schema_version: string;
  executive_summary: string;
  findings: Array<{
    finding_id: string;
    domain: string;
    statement: string;
    confidence: number;
    evidence: Array<{
      evidence_id: string;
      record_type: string;
      source_dataset?: string | null;
      currency?: string | null;
    }>;
    limitations: string[];
  }>;
  recommendations: Array<{ guidance: string }>;
  missing_information: string[];
}

export interface SimulationScenario {
  id: string;
  scenario_key: string;
  name: string;
  description: string;
  scenario_version: string;
}

export interface SimulationRun {
  id: string;
  scenario_id: string;
  scenario_version: string;
  seed: number;
  generator_version: string;
  status: string;
  event_count: number;
  events_by_type: Record<string, number>;
  created_at: string | null;
}

