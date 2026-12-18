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

export interface NovaMartDashboard {
  dataset: string;
  business_name: string;
  currency: string;
  business_timezone: string;
  period_start: string;
  period_end_exclusive: string;
  coverage: string;
  record_count: number;
  sales: {
    total_orders: number;
    paid_orders: number;
    gross_revenue: string;
    successful_refunds: string;
    net_revenue: string;
    average_paid_order_value: string | null;
    paid_revenue_by_category: Array<{ category: string; revenue: string }>;
  };
  inventory: { low_stock_rows: number; out_of_stock_rows: number; late_purchase_orders: number };
  marketing: { spend: string; attributed_revenue: string; roas: string | null };
  payments: { attempts: number; failed_attempts: number; failure_rate: string | null };
  customer_experience: { tickets: number; average_rating: number | null; negative_reviews_rating_1_or_2: number };
  promotions: { paid_redemptions: number; paid_revenue: string };
  limitations: string[];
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
  question: string;
  intent: string;
  data_mode: "HISTORICAL" | "SIMULATED" | "COMBINED";
  simulation_run_id: string | null;
  business_timezone: string;
  period_start: string;
  period_end_exclusive: string;
  source_coverage: string[];
  executive_summary: string;
  agents_consulted: string[];
  agent_activity: Array<{
    agent_name: string;
    status: "COMPLETED" | "SKIPPED";
    iteration: number;
    input_summary: Record<string, unknown>;
    output_summary: Record<string, unknown>;
  }>;
  findings: Array<{
    finding_id: string;
    domain: string;
    statement: string;
    classification: string;
    confidence: number;
    record_origins: string[];
    evidence: Array<{
      evidence_id: string;
      record_type: string;
      record_ids: string[];
      aggregate_query: string | null;
      source_provenance: Array<{
        dataset_version_id: string | null;
        ingestion_batch_id: string | null;
      }>;
      source_dataset?: string | null;
      source_version: string | null;
      ingestion_batch_id: string | null;
      simulation_run_id: string | null;
      record_origin: string[];
      period_start: string | null;
      period_end_exclusive: string | null;
      currency?: string | null;
      unit: string | null;
      metric_version: string | null;
      limitations: string[];
    }>;
    metrics: Array<{
      metric_name: string;
      value: string;
      unit: string;
      currency: string | null;
      period_start: string | null;
      period_end_exclusive: string | null;
      dimensions: Record<string, string>;
    }>;
    limitations: string[];
  }>;
  root_cause_assessment: {
    candidate_causes: Array<{
      cause: string;
      classification: string;
      supporting_evidence_ids: string[];
      contradictory_evidence_ids: string[];
      confidence_explanation: string;
      limitations: string[];
    }>;
  };
  cross_domain_relationships: string[];
  recommendations: Array<{
    recommendation_id: string;
    guidance: string;
    rationale: string;
    linked_finding_ids: string[];
    linked_evidence_ids: string[];
    expected_impact: string;
    risks: string[];
    prerequisites: string[];
  }>;
  proposed_action_references: string[];
  missing_information: string[];
  assumptions: string[];
  limitations: string[];
  additional_investigation_cycles: number;
  generated_at: string;
}

export interface SimulationScenario {
  id: string;
  scenario_key: string;
  name: string;
  description: string;
  scenario_version: string;
  configuration?: {
    start_date: string;
    duration_days: number;
    currency: string;
    products: Array<{
      product_key: string;
      source_product_id?: string | null;
      source_warehouse_id?: string | null;
      opening_stock: number;
      reorder_level: number;
    }>;
    campaigns: Array<{
      campaign_key: string;
      source_campaign_id?: string | null;
      channel: string;
    }>;
    support_categories: string[];
  };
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
  coverage_start_date: string | null;
  coverage_end_date: string | null;
  created_at: string | null;
}

export interface SimulationEvent {
  id: string;
  event_key: string;
  event_type: string;
  entity_key: string;
  occurred_at: string;
  record_origin: string;
  scenario_id: string;
  scenario_version: string;
  seed: number;
  generator_version: string;
  payload: Record<string, unknown>;
}

export interface SimulationCatalog {
  available: boolean;
  store?: string;
  currency: string | null;
  timezone?: string;
  products: Array<{
    id: string;
    name: string;
    price: string;
    category: string;
    stock_locations: Array<{
      warehouse_id: string;
      warehouse: string;
      quantity_on_hand: number;
      reorder_level: number;
    }>;
  }>;
  campaigns: Array<{ id: string; name: string; channel: string }>;
}

export interface IncidentHistoryItem {
  id: string;
  title: string;
  summary: string;
  severity: string;
  status: string;
  domains: string[];
  root_cause_classification: string;
  root_cause_summary: string | null;
  record_origins: string[];
  period_start: string | null;
  period_end: string | null;
  created_at: string | null;
  learning_document_id: string | null;
  learning_version: number | null;
  indexing_status: "PENDING" | "INDEXED" | "FAILED" | null;
  outcomes: Array<{
    status: string;
    measured_outcome: Record<string, unknown> | null;
    evidence_refs: Array<Record<string, unknown>>;
    measured_at: string | null;
  }>;
}

