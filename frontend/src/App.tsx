import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import {
  apiRequest,
  type ConversationMessage,
  type ConversationSummary,
  type CurrentUser,
  type NovaMartDashboard,
  type InvestigationReport,
  type InvestigationStatus,
  type IncidentHistoryItem,
  type SimulationEvent,
  type SimulationRun,
  type SimulationCatalog,
  type SimulationScenario,
  type UserRole,
  login,
  logout,
  restoreSession,
} from "./lib/api";

type Route = "/" | "/assistant" | "/simulations" | "/actions" | "/memory" | "/users";
type SessionState = "loading" | "anonymous" | "authenticated";

const roleLabels: Record<UserRole, string> = {
  ADMIN: "Administrator",
  OPS_MANAGER: "Operations manager",
  ANALYST: "Analyst",
};

function simulationCoverageLabel(run: SimulationRun): string {
  if (!run.coverage_start_date || !run.coverage_end_date) return "No dated events";
  return `Covers ${run.coverage_start_date} to ${run.coverage_end_date}`;
}

function simulationDomainLabels(run: SimulationRun): string[] {
  const events = run.events_by_type ?? {};
  const labels: Array<[string, string[]]> = [
    ["Sales", ["sales.daily"]],
    ["Payments", ["payment.daily"]],
    ["Product funnel", ["product.funnel"]],
    ["Inventory", ["inventory.snapshot", "inventory.movement"]],
    ["Campaigns", ["campaign.metric", "campaign.status"]],
    ["Support", ["support.ticket", "support.event"]],
  ];
  return labels
    .filter(([, eventTypes]) => eventTypes.some((eventType) => (events[eventType] ?? 0) > 0))
    .map(([label]) => label);
}

function routeFromLocation(): Route {
  const path = window.location.pathname;
  if (path === "/assistant" || path === "/simulations" || path === "/actions" || path === "/memory" || path === "/users") return path;
  return "/";
}

function App() {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [sessionState, setSessionState] = useState<SessionState>("loading");
  const [route, setRoute] = useState<Route>(routeFromLocation);

  useEffect(() => {
    let active = true;
    const restore = async () => {
      const currentUser = await restoreSession();
      if (!active) return;
      setUser(currentUser);
      setSessionState(currentUser ? "authenticated" : "anonymous");
    };
    void restore();
    const onPopState = () => setRoute(routeFromLocation());
    const onExpired = () => {
      setUser(null);
      setSessionState("anonymous");
    };
    window.addEventListener("popstate", onPopState);
    window.addEventListener("auth:expired", onExpired);
    return () => {
      active = false;
      window.removeEventListener("popstate", onPopState);
      window.removeEventListener("auth:expired", onExpired);
    };
  }, []);

  const navigate = useCallback((nextRoute: Route) => {
    window.history.pushState({}, "", nextRoute);
    setRoute(nextRoute);
  }, []);

  const permittedRoute = !user
    ? route
    : route === "/users" && user.role !== "ADMIN"
      ? "/"
    : (route === "/simulations" || route === "/actions" || route === "/memory") && user.role === "ANALYST"
        ? "/"
        : route;

  useEffect(() => {
    if (sessionState === "authenticated" && permittedRoute !== route) navigate(permittedRoute);
  }, [navigate, permittedRoute, route, sessionState]);

  const handleLogin = async (email: string, password: string) => {
    const currentUser = await login(email, password);
    setUser(currentUser);
    setSessionState("authenticated");
    navigate("/");
  };

  const handleLogout = async () => {
    await logout().catch(() => undefined);
    setUser(null);
    setSessionState("anonymous");
    navigate("/");
  };

  if (sessionState === "loading") {
    return <div className="full-screen-state">Checking your secure session…</div>;
  }
  if (!user) return <LoginPage onLogin={handleLogin} />;

  return (
    <AppShell user={user} route={permittedRoute} onNavigate={navigate} onLogout={handleLogout}>
      {permittedRoute === "/assistant" ? (
        <AssistantPage user={user} />
      ) : permittedRoute === "/simulations" ? (
        <SimulationsPage />
      ) : permittedRoute === "/users" ? (
        <UsersPage />
      ) : permittedRoute === "/actions" ? (
        <ActionsPage user={user} />
      ) : permittedRoute === "/memory" ? (
        <MemoryPage />
      ) : (
        <DashboardPage />
      )}
    </AppShell>
  );
}

function LoginPage({ onLogin }: { onLogin: (email: string, password: string) => Promise<void> }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await onLogin(email, password);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to sign in. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="login-screen">
      <section className="login-panel">
        <div className="brand-lockup">
          <div className="brand-mark">OB</div>
          <div>
            <span className="brand-eyebrow">OPERATIONS INTELLIGENCE</span>
            <strong>Ops Brain</strong>
          </div>
        </div>
        <div className="login-copy">
          <span className="eyebrow">PRIVATE WORKSPACE</span>
          <h1>See the signal<br />behind every operation.</h1>
          <p>Bring sales, inventory and customer signals into one evidence-led workspace.</p>
        </div>
        <form onSubmit={submit} className="login-form">
          <label htmlFor="email">Work email</label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@company.com"
            required
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="Enter your password"
            required
          />
          {error && <div className="inline-error" role="alert">{error}</div>}
          <button className="primary-button login-button" disabled={busy}>
            {busy ? "Signing in…" : "Sign in securely"}
            <span aria-hidden="true">→</span>
          </button>
          <p className="login-footnote">Access is managed by your workspace administrator.</p>
        </form>
      </section>
      <aside className="login-aside">
        <div className="aside-grid" />
        <div className="orbit orbit-one" />
        <div className="orbit orbit-two" />
        <div className="aside-caption">
          <div className="live-indicator"><span /> PRIVATE DATA ENVIRONMENT</div>
          <h2>Operational clarity,<br />grounded in evidence.</h2>
          <p>Historical and simulated information stay clearly labeled and separate.</p>
        </div>
        <div className="aside-footer">AI E-COMMERCE OPERATIONS BRAIN <span>•</span> 0.1</div>
      </aside>
    </main>
  );
}

function AppShell({
  user,
  route,
  onNavigate,
  onLogout,
  children,
}: {
  user: CurrentUser;
  route: Route;
  onNavigate: (route: Route) => void;
  onLogout: () => Promise<void>;
  children: ReactNode;
}) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigation: { route: Route; label: string; icon: string; roles?: UserRole[] }[] = [
    { route: "/", label: "Overview", icon: "◫" },
    { route: "/assistant", label: "Assistant", icon: "✳" },
    { route: "/simulations", label: "Simulations", icon: "⟳", roles: ["ADMIN", "OPS_MANAGER"] },
    { route: "/actions", label: "Action approvals", icon: "✓", roles: ["ADMIN", "OPS_MANAGER"] },
    { route: "/users", label: "Team access", icon: "♙", roles: ["ADMIN"] },
  ];
  navigation.splice(4, 0, { route: "/memory", label: "Incident memory", icon: "M", roles: ["ADMIN", "OPS_MANAGER"] });
  const visibleNavigation = navigation.filter((item) => !item.roles || item.roles.includes(user.role));

  const chooseRoute = (nextRoute: Route) => {
    onNavigate(nextRoute);
    setMobileOpen(false);
  };

  return (
    <div className="app-frame">
      <aside className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
        <div className="sidebar-brand">
          <div className="brand-mark small-mark">OB</div>
          <div><strong>Ops Brain</strong><span>OPERATIONS BRAIN</span></div>
        </div>
        <div className="workspace-label">WORKSPACE <span>LOCAL</span></div>
        <nav className="side-navigation" aria-label="Main navigation">
          {visibleNavigation.map((item) => (
            <button
              key={item.route}
              className={`nav-link ${route === item.route ? "nav-link-active" : ""}`}
              onClick={() => chooseRoute(item.route)}
            >
              <span className="nav-icon">{item.icon}</span><span>{item.label}</span>
              {route === item.route && <span className="nav-active-bar" />}
            </button>
          ))}
        </nav>
        <div className="sidebar-note">
          <div className="note-icon">i</div>
          <div><strong>Evidence first</strong><span>Every metric carries its source and context.</span></div>
        </div>
        <div className="sidebar-bottom">
          <div className="connection-status"><span /> API connected</div>
          <span>Workspace v0.1.0</span>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <button className="mobile-menu" onClick={() => setMobileOpen((open) => !open)} aria-label="Toggle menu">
            ☰
          </button>
          <div className="breadcrumbs"><span>Workspace</span><b>/</b><strong>{visibleNavigation.find((item) => item.route === route)?.label}</strong></div>
          <div className="topbar-actions">
            <span className="topbar-context"><span className="context-dot" /> Private environment</span>
            <div className="user-menu">
              <div className="user-avatar">{user.display_name.slice(0, 1).toUpperCase()}</div>
              <div className="user-details"><strong>{user.display_name}</strong><span>{roleLabels[user.role]}</span></div>
              <button className="logout-button" onClick={() => void onLogout()} aria-label="Sign out" title="Sign out">↪</button>
            </div>
          </div>
        </header>
        <main className="page-content">{children}</main>
      </div>
    </div>
  );
}

function PageHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="page-heading">
      <div><span className="eyebrow">{eyebrow}</span><h1>{title}</h1><p>{description}</p></div>
      {action && <div className="heading-action">{action}</div>}
    </div>
  );
}

function DashboardPage() {
  const [data, setData] = useState<NovaMartDashboard | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setData(await apiRequest<NovaMartDashboard>("/dashboard/novamart"));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The dashboard could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  const money = (value: string | null | undefined) => value == null
    ? "Not available"
    : new Intl.NumberFormat("en-IN", { style: "currency", currency: data?.currency || "INR" }).format(Number(value));

  return (
    <>
      <PageHeading eyebrow="NOVAMART SAMPLE BUSINESS OVERVIEW" title="A clear view of store operations." description="Synthetic NovaMart source data for sales, stock, campaigns, payments and customer signals. It is not live EPAM or store data." action={<button className="secondary-button" onClick={() => void load()} disabled={loading}>Refresh</button>} />
      {loading ? <LoadingPanel label="Loading NovaMart data…" /> : error ? <ErrorPanel message={error} retry={() => void load()} /> : data?.coverage === "NO_DATA" ? (
        <div className="empty-dashboard"><span className="eyebrow">DATA NOT LOADED</span><h2>NovaMart history is not available yet.</h2><p>{data.limitations[0]}</p></div>
      ) : data ? (
        <>
          <div className="overview-toolbar">
            <div className="filter-chip"><span className="filter-label">STORE</span><strong>{data.business_name}</strong></div>
            <div className="filter-chip"><span className="filter-label">PERIOD</span><strong>{data.period_start} to {data.period_end_exclusive}</strong></div>
            <div className="timezone-note">Business timezone <strong>{data.business_timezone}</strong></div>
          </div>
          <div className="metric-grid">
            {[
              { label: "Net paid sales", value: money(data.sales?.net_revenue), helper: "After successful refunds" },
              { label: "Paid orders", value: data.sales?.paid_orders.toLocaleString("en-IN") ?? "—", helper: `${data.sales?.total_orders.toLocaleString("en-IN") ?? 0} total orders` },
              { label: "Average order value", value: money(data.sales?.average_paid_order_value), helper: "Paid orders only" },
              { label: "Low stock checks", value: data.inventory?.low_stock_rows.toLocaleString("en-IN") ?? "—", helper: `${data.inventory?.out_of_stock_rows ?? 0} out of stock` },
              { label: "Campaign ROAS", value: data.marketing?.roas ?? "Not available", helper: `${money(data.marketing?.spend)} campaign spend` },
              { label: "Payment failures", value: data.payments?.failed_attempts.toLocaleString("en-IN") ?? "—", helper: `${data.payments?.failure_rate ?? "Not available"}% of attempts` },
              { label: "Customer rating", value: data.customer_experience?.average_rating?.toFixed(2) ?? "Not available", helper: `${data.customer_experience?.negative_reviews_rating_1_or_2 ?? 0} low-rated reviews` },
              { label: "Promotion orders", value: data.promotions?.paid_redemptions.toLocaleString("en-IN") ?? "—", helper: money(data.promotions?.paid_revenue) },
            ].map((metric) => <article className="metric-card" key={metric.label}><div className="metric-top"><span>{metric.label}</span></div><strong className="metric-value">{metric.value}</strong><span className="metric-helper">{metric.helper}</span></article>)}
          </div>
          <section className="surface-card category-summary">
            <div className="section-title"><div><span className="eyebrow">PAID SALES</span><h2>Leading product categories</h2></div><span className="data-badge currency-badge">{data.currency}</span></div>
            {(data.sales?.paid_revenue_by_category ?? []).slice(0, 5).map((item) => <div className="category-row" key={item.category}><span>{item.category}</span><strong>{money(item.revenue)}</strong></div>)}
          </section>
          <div className="provenance-panel"><div className="provenance-title"><strong>How to read these numbers</strong></div><p>Sales are successful payments before refunds. Net sales subtract successful refunds. Campaign-attributed sales are not proof that ads caused sales; stock is a latest snapshot, not a daily history.</p><ul>{data.limitations.map((item) => <li key={item}>{item}</li>)}</ul></div>
        </>
      ) : null}
      <div className="coverage-footer"><div><span className="coverage-dot" /><span>Data coverage</span><strong>{data?.coverage || "Checking"}</strong></div><span>Metrics come from normalized NovaMart records.</span></div>
    </>
  );
}
interface SavedIncidentState {
  incident_id: string;
  learning_document_id: string;
  indexing_status: "PENDING" | "INDEXED" | "FAILED";
}

function AssistantPage({ user }: { user: CurrentUser }) {
  const canUseSimulations = user.role === "ADMIN" || user.role === "OPS_MANAGER";
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDateExclusive, setEndDateExclusive] = useState("");
  const [dataMode, setDataMode] = useState<"HISTORICAL" | "SIMULATED" | "COMBINED">(
    canUseSimulations ? "SIMULATED" : "HISTORICAL",
  );
  const [simulationRuns, setSimulationRuns] = useState<SimulationRun[]>([]);
  const [simulationRunId, setSimulationRunId] = useState("");
  const [simulationRunsError, setSimulationRunsError] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [investigationResults, setInvestigationResults] = useState<
    Record<string, { status: string; report?: InvestigationReport; error?: string }>
  >({});
  const [savedIncidents, setSavedIncidents] = useState<Record<string, SavedIncidentState>>({});
  const [incidentSaving, setIncidentSaving] = useState<string | null>(null);
  const [incidentIndexing, setIncidentIndexing] = useState<string | null>(null);
  const [incidentActions, setIncidentActions] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!canUseSimulations) return;
    let active = true;
    apiRequest<SimulationRun[]>("/simulations/runs")
      .then((runs) => {
        if (!active) return;
        const completedRuns = runs.filter((run) => run.status === "COMPLETED");
        setSimulationRuns(completedRuns);
        setSimulationRunId((current) => current || completedRuns[0]?.id || "");
      })
      .catch((reason) => {
        if (active) {
          setSimulationRunsError(
            reason instanceof Error ? reason.message : "Simulation runs could not be loaded.",
          );
        }
      });
    return () => { active = false; };
  }, [canUseSimulations]);

  const trackInvestigation = useCallback(async (investigationId: string) => {
    try {
      for (let attempt = 0; attempt < 90; attempt += 1) {
        const state = await apiRequest<InvestigationStatus>(`/investigations/${investigationId}`);
        if (state.status === "COMPLETED") {
          const report = await apiRequest<InvestigationReport>(
            `/investigations/${investigationId}/report`,
          );
          setInvestigationResults((current) => ({
            ...current,
            [investigationId]: { status: state.status, report },
          }));
          return;
        }
        if (state.status === "FAILED" || state.status === "CANCELLED") {
          setInvestigationResults((current) => ({
            ...current,
            [investigationId]: {
              status: state.status,
              error: state.failure_category || "INVESTIGATION_FAILED",
            },
          }));
          return;
        }
        setInvestigationResults((current) => ({
          ...current,
          [investigationId]: { status: state.status },
        }));
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
      }
      setInvestigationResults((current) => ({
        ...current,
        [investigationId]: { status: "RUNNING" },
      }));
    } catch (reason) {
      setInvestigationResults((current) => ({
        ...current,
        [investigationId]: {
          status: "UNAVAILABLE",
          error: reason instanceof Error ? reason.message : "Investigation status is unavailable.",
        },
      }));
    }
  }, []);

  const loadConversations = useCallback(async () => {
    setLoading(true);
    try {
      const result = await apiRequest<{ items: ConversationSummary[] }>("/conversations");
      setConversations(result.items);
      if (!selectedId && result.items[0]) setSelectedId(result.items[0].id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Conversations could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [selectedId]);

  useEffect(() => { void loadConversations(); }, [loadConversations]);
  useEffect(() => {
    if (!selectedId) { setMessages([]); return; }
    let active = true;
    void apiRequest<{ items: ConversationMessage[] }>(`/conversations/${selectedId}/messages`)
      .then((result) => {
        if (!active) return;
        setMessages(result.items);
        result.items.forEach((message) => {
          const investigationId = message.metadata.investigation_id;
          if (typeof investigationId === "string") void trackInvestigation(investigationId);
        });
      })
      .catch((reason: unknown) => { if (active) setError(reason instanceof Error ? reason.message : "Messages could not be loaded."); });
    return () => { active = false; };
  }, [selectedId, trackInvestigation]);

  const startConversation = async () => {
    setError("");
    try {
      const conversation = await apiRequest<ConversationSummary>("/conversations", {
        method: "POST",
        body: JSON.stringify({ title: "New conversation" }),
      });
      setConversations((items) => [conversation, ...items]);
      setSelectedId(conversation.id);
      setMessages([]);
      setNotice("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "A conversation could not be started.");
    }
  };

  const sendMessage = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedId || !draft.trim()) return;
    if (Boolean(startDate) !== Boolean(endDateExclusive)) {
      setError("Choose both dates, or leave both blank to use the full available period.");
      return;
    }
    if (startDate && endDateExclusive) {
      const start = Date.parse(`${startDate}T00:00:00Z`);
      const end = Date.parse(`${endDateExclusive}T00:00:00Z`);
      if (end <= start || (end - start) / 86_400_000 > 366) {
        setError("The end date must follow the start date, and a period can be at most 366 days.");
        return;
      }
    }
    setSaving(true);
    setError("");
    try {
      const saved = await apiRequest<ConversationMessage>(`/conversations/${selectedId}/messages`, {
        method: "POST",
        body: JSON.stringify({
          content: draft,
          data_mode: dataMode,
          simulation_run_id: dataMode === "HISTORICAL" ? null : simulationRunId,
          start_date: startDate || null,
          end_date_exclusive: endDateExclusive || null,
        }),
      });
      setMessages((items) => [...items, saved]);
      setDraft("");
      const investigationId = saved.metadata.investigation_id;
      if (typeof investigationId === "string") {
        setInvestigationResults((current) => ({
          ...current,
          [investigationId]: { status: "QUEUED" },
        }));
        void trackInvestigation(investigationId);
        setNotice("Your question was saved and the investigation is queued.");
      }
      setConversations((items) => items.map((item) => item.id === selectedId ? { ...item, message_count: item.message_count + 1 } : item));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Your message could not be saved.");
    } finally {
      setSaving(false);
    }
  };

  const saveIncident = async (investigationId: string, report: InvestigationReport) => {
    setIncidentSaving(investigationId);
    setError("");
    try {
      const domains = [...new Set(report.findings.map((finding) => finding.domain))]
        .filter((domain) => domain !== "GENERAL" && domain !== "MEMORY").slice(0, 5);
      const payload = {
        investigation_id: investigationId,
        title: report.question.slice(0, 200) || "Business investigation",
        summary: `${report.question}\n\n${report.executive_summary}\n\nActions taken or follow-up: ${incidentActions[investigationId]?.trim()}`.slice(0, 8000),
        domains: domains.length ? domains : ["GENERAL"],
        record_origins: report.data_mode === "COMBINED" ? ["HISTORICAL", "SIMULATED"] : [report.data_mode],
        simulation_run_id: report.data_mode === "HISTORICAL" ? null : report.simulation_run_id,
        period_start: report.period_start,
        period_end: report.period_end_exclusive,
        root_cause_classification: "UNKNOWN",
        outcome_status: "NOT_MEASURED",
      };
      const result = await apiRequest<SavedIncidentState>("/incidents/learn", {
        method: "POST", body: JSON.stringify(payload),
      });
      setSavedIncidents((current) => ({ ...current, [investigationId]: result }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Incident could not be saved to memory.");
    } finally {
      setIncidentSaving(null);
    }
  };

  const retryIncidentIndex = async (investigationId: string, documentId: string) => {
    setIncidentIndexing(investigationId);
    setError("");
    try {
      await apiRequest<void>(`/incidents/learning-documents/${documentId}/index`, { method: "POST" });
      setSavedIncidents((current) => ({
        ...current,
        [investigationId]: { ...current[investigationId], indexing_status: "INDEXED" },
      }));
      setNotice("Incident facts are now indexed for future similarity search.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Incident memory indexing could not be retried.");
    } finally {
      setIncidentIndexing(null);
    }
  };

  return (
    <>
      <PageHeading eyebrow="AI ASSISTANT" title="Your operations workspace." description="Keep questions and evidence organized in private conversations." action={<button className="primary-button" onClick={() => void startConversation()}><span>＋</span> New conversation</button>} />
      <div className="assistant-layout">
        <aside className="conversation-rail">
          <div className="rail-heading"><span>CONVERSATIONS</span><button onClick={() => void startConversation()} aria-label="New conversation">＋</button></div>
          {loading ? <div className="rail-loading">Loading…</div> : conversations.length === 0 ? (
            <div className="rail-empty">No conversations yet.<br />Start a private workspace.</div>
          ) : conversations.map((item) => (
            <button key={item.id} className={`conversation-item ${selectedId === item.id ? "conversation-item-active" : ""}`} onClick={() => { setSelectedId(item.id); setNotice(""); }}>
              <span className="conversation-avatar">◌</span><span className="conversation-copy"><strong>{item.title}</strong><small>{item.message_count} messages</small></span>
            </button>
          ))}
          <div className="rail-privacy"><span>⌑</span> Only you can access your conversations.</div>
        </aside>
        <section className="chat-panel">
          {!selectedId ? (
            <div className="chat-empty"><div className="chat-empty-icon">✳</div><h2>Start with a business question.</h2><p>Your conversation history is private to your account and carries its selected data mode.</p><button className="primary-button" onClick={() => void startConversation()}>Start a conversation <span>→</span></button></div>
          ) : (
            <>
              <div className="chat-header"><div><span className="eyebrow">PRIVATE CONVERSATION</span><h2>{conversations.find((item) => item.id === selectedId)?.title || "New conversation"}</h2></div><span className={`data-badge ${dataMode === "HISTORICAL" ? "historical-badge" : "simulated-badge"}`}>{dataMode === "HISTORICAL" ? "SYNTHETIC SOURCE" : dataMode}</span></div>
              <div className="message-list">
                {messages.length === 0 ? <div className="chat-prompt"><span>✳</span><strong>What would you like to understand?</strong><p>Try a question about sales performance, customer feedback or operational coverage.</p></div> : messages.map((message) => {
                  const rawInvestigationId = message.metadata.investigation_id;
                  const investigationId = typeof rawInvestigationId === "string" ? rawInvestigationId : null;
                  const result = investigationId ? investigationResults[investigationId] : undefined;
                  const status = result?.status || String(message.metadata.investigation_workflow || "");
                  const statusLabel = status === "QUEUED" ? "Investigation queued…"
                    : status === "RUNNING" ? "Investigating…"
                      : status === "COMPLETED" ? "Answer ready"
                        : status === "FAILED" || status === "CANCELLED" ? `Investigation ${status.toLowerCase()}: ${result?.error || "see investigation status"}`
                          : status === "UNAVAILABLE" ? `Investigation status unavailable: ${result?.error || "try refreshing"}`
                            : status === "NOT_CONFIGURED" ? "Saved only · no investigation was started for this older message"
                              : "";
                  const showExecutiveSummary = Boolean(
                    result?.report && /business health|executive summary|summari[sz]/i.test(result.report.question),
                  );
                  return (
                    <article key={message.id} className="message-row">
                      <div className="message-avatar">{message.role === "USER" ? "Y" : "N"}</div>
                      <div className="message-body">
                        <div className="message-meta"><strong>{message.role === "USER" ? "You" : "Ops Brain"}</strong><time>{new Date(message.created_at).toLocaleString()}</time></div>
                        <p>{message.content}</p>
                        {message.role === "USER" && typeof message.metadata.data_mode === "string" && (
                          <small className="message-mode">{message.metadata.data_mode}{typeof message.metadata.simulation_run_id === "string" ? ` · run ${message.metadata.simulation_run_id}` : ""}</small>
                        )}
                        {statusLabel && <small className="message-status">{statusLabel}</small>}
                        {investigationId && result?.report && (
                          <div className="investigation-result">
                            <strong>Answer</strong>
                            {result.report.agents_consulted.length > 0 && (
                              <p className="answer-agents">Investigated by: {result.report.agents_consulted.map(readableDomain).join(", ")}{result.report.additional_investigation_cycles > 0 ? ` · reflection added ${result.report.additional_investigation_cycles} follow-up check(s)` : ""}</p>
                            )}
                            {showExecutiveSummary && <p className="answer-executive-summary">{result.report.executive_summary}</p>}
                            <details className="answer-details">
                              <summary>Agent workflow details ({(result.report.agent_activity ?? []).length} steps)</summary>
                              {(result.report.agent_activity ?? []).length > 0 ? (
                                <div className="agent-activity-list">
                                  {result.report.agent_activity.map((activity) => (
                                    <p key={`${activity.agent_name}-${activity.iteration}`}>
                                      <strong>{activity.agent_name.replaceAll("_", " ")}:</strong> {agentActivityText(activity)}
                                    </p>
                                  ))}
                                </div>
                              ) : (
                                <p className="investigation-limitations">This backend response did not include per-agent activity details.</p>
                              )}
                            </details>
                            {result.report.findings.map((finding) => (
                              <section className="answer-point" key={finding.finding_id}>
                                <h4>{readableDomain(finding.domain)}</h4>
                                <p>{plainFindingText(finding)}</p>
                                <FindingVisuals finding={finding} />
                              </section>
                            ))}
                            {result.report.root_cause_assessment.candidate_causes.some((cause) => cause.classification === "UNKNOWN") && (
                              <p className="answer-cause">I can’t confirm what caused this from the available data.</p>
                            )}
                            {result.report.recommendations.length > 0 && (
                              <section className="answer-next">
                                <h4>What you could do next</h4>
                                {result.report.recommendations.map((recommendation) => <p key={recommendation.recommendation_id}>{recommendation.guidance}</p>)}
                              </section>
                            )}
                            {canUseSimulations && (
                              <div className="incident-memory-save">
                                {savedIncidents[investigationId] ? (
                                  <div className="incident-save-status">
                                    <small>Saved to Incident memory · outcome not measured</small>
                                    {savedIncidents[investigationId].indexing_status === "INDEXED" ? (
                                      <small>Search indexing ready · incident {savedIncidents[investigationId].incident_id.slice(0, 8)}</small>
                                    ) : (
                                      <>
                                        <small>Incident facts are saved, but semantic search indexing is {savedIncidents[investigationId].indexing_status.toLowerCase()}.</small>
                                        <button className="secondary-button" disabled={incidentIndexing === investigationId}
                                          onClick={() => void retryIncidentIndex(investigationId, savedIncidents[investigationId].learning_document_id)}>
                                          {incidentIndexing === investigationId ? "Retrying index…" : "Retry memory indexing"}
                                        </button>
                                      </>
                                    )}
                                  </div>
                                ) : (
                                  <>
                                    <label className="field-label" htmlFor={`incident-actions-${investigationId}`}>Actions taken or follow-up</label>
                                    <textarea id={`incident-actions-${investigationId}`} className="form-textarea" maxLength={4000}
                                      placeholder="Describe what was actually done. If no action has been taken, say so."
                                      value={incidentActions[investigationId] || ""}
                                      onChange={(event) => setIncidentActions((current) => ({ ...current, [investigationId]: event.target.value }))} />
                                    <button className="secondary-button" disabled={incidentSaving === investigationId || !incidentActions[investigationId]?.trim()}
                                      onClick={() => void saveIncident(investigationId, result.report!)}>
                                      {incidentSaving === investigationId ? "Saving incident…" : "Save incident and actions"}
                                    </button>
                                  </>
                                )}
                              </div>
                            )}
                            <details className="report-evidence answer-details">
                              <summary>See supporting details</summary>
                              <div className="report-context">
                                <span>{result.report.data_mode === "SIMULATED" ? "Simulation data" : result.report.data_mode === "COMBINED" ? "Synthetic source + simulation" : "Synthetic NovaMart source"}</span>
                                <span>{result.report.period_start} to {result.report.period_end_exclusive}</span>
                                <span>{result.report.business_timezone}</span>
                                <span>Sources: {result.report.source_coverage.map((source) => source.includes("novamart") ? "NovaMart sample" : source).join(", ") || "none"}</span>
                              </div>
                              {!showExecutiveSummary && <p>{result.report.executive_summary}</p>}
                              {result.report.findings.map((finding) => (
                                <details className="report-evidence" key={`details-${finding.finding_id}`}>
                                  <summary>{readableDomain(finding.domain)} details</summary>
                                  <p>{finding.statement}</p>
                                  {finding.metrics.map((metric, index) => (
                                    <div className="report-metric" key={`${metric.metric_name}-${index}`}>
                                      <span>{metric.metric_name.replaceAll("_", " ")}</span>
                                      <strong>{metric.value}{metric.currency ? ` ${metric.currency}` : metric.unit ? ` ${metric.unit}` : ""}</strong>
                                      <small>{metric.period_start || ""}{metric.period_end_exclusive ? ` to ${metric.period_end_exclusive}` : ""}{Object.entries(metric.dimensions).map(([key, value]) => ` · ${key}: ${value}`).join("")}</small>
                                    </div>
                                  ))}
                                  {finding.evidence.map((item) => (
                                    <div className="evidence-item" key={item.evidence_id}>
                                      <strong>{item.record_type}</strong>
                                      <small>{item.source_dataset || "Source not specified"} · {item.record_origin.join(", ")}</small>
                                      <small>Evidence ID: {item.evidence_id}</small>
                                      {item.aggregate_query && <small>{item.aggregate_query}</small>}
                                      {item.limitations.length > 0 && <small>Limits: {item.limitations.join("; ")}</small>}
                                    </div>
                                  ))}
                                  {finding.limitations.map((limitation) => <small className="investigation-limitations" key={limitation}>{limitation}</small>)}
                                </details>
                              ))}
                              {result.report.root_cause_assessment.candidate_causes.map((candidate, index) => <p key={`cause-${index}`}>{readableCause(candidate.classification, candidate.cause)} <small>{candidate.confidence_explanation}</small></p>)}
                              {result.report.missing_information.length > 0 && <small className="investigation-limitations">More information needed: {result.report.missing_information.join("; ")}</small>}
                              {result.report.limitations.map((limitation) => <small key={limitation}>Limit: {limitation}</small>)}
                            </details>
                          </div>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
              {notice && <div className="notice-bar"><span>✓</span>{notice}</div>}
              {error && <div className="inline-error assistant-error">{error}</div>}
              <form className="composer" onSubmit={(event) => void sendMessage(event)}>
                <textarea value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="What would you like to know about the business?" rows={3} maxLength={10_000} />
                <div className="composer-controls">
                  <label className="field-label" htmlFor="assistant-data-mode">Data mode</label>
                  <select id="assistant-data-mode" className="form-select" value={dataMode} onChange={(event) => setDataMode(event.target.value as "HISTORICAL" | "SIMULATED" | "COMBINED")}>
                    <option value="HISTORICAL">Synthetic NovaMart source data</option>
                    <option value="SIMULATED" disabled={!canUseSimulations}>Simulation only</option>
                    <option value="COMBINED" disabled={!canUseSimulations}>Synthetic source + simulation</option>
                  </select>
                  <div className="date-range-control">
                    <label className="field-label" htmlFor="assistant-start-date">Start date</label>
                    <input id="assistant-start-date" className="form-input" type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} />
                    <label className="field-label" htmlFor="assistant-end-date">End date (exclusive)</label>
                    <input id="assistant-end-date" className="form-input" type="date" value={endDateExclusive} min={startDate || undefined} onChange={(event) => setEndDateExclusive(event.target.value)} />
                    <small>Leave both blank to search all available dates.</small>
                  </div>
                  {dataMode !== "HISTORICAL" && (
                    <>
                      <label className="field-label" htmlFor="assistant-simulation-run">Completed simulation run</label>
                      <select id="assistant-simulation-run" className="form-select" value={simulationRunId} onChange={(event) => setSimulationRunId(event.target.value)} disabled={simulationRuns.length === 0}>
                        <option value="">Select a run</option>
                        {simulationRuns.map((run) => <option value={run.id} key={run.id}>{simulationCoverageLabel(run)} · {simulationDomainLabels(run).join(", ")} · {run.generator_version} · seed {run.seed}</option>)}
                      </select>
                      {simulationRunsError && <small className="inline-error">{simulationRunsError}</small>}
                      {simulationRuns.length === 0 && !simulationRunsError && <small>Create a completed run from Simulations before investigating simulated data.</small>}
                    </>
                  )}
                </div>
                <div className="composer-footer"><span><span className="composer-lock">⌑</span> Private history · {dataMode} investigation</span><button className="primary-button" disabled={saving || !draft.trim() || (dataMode !== "HISTORICAL" && !simulationRunId)}>{saving ? "Sending…" : "Ask"}<span>↑</span></button></div>
              </form>
            </>
                )}
        </section>
      </div>
    </>
  );
}

function plainFindingText(finding: InvestigationReport["findings"][number]): string {
  const statement = finding.statement;
  const novamartSales = statement.match(
    /From (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2}), EPAM Store had ([\d,]+) orders, including ([\d,]+) paid orders\. Paid sales before refunds were ([A-Z]{3}) ([\d,.]+); after ([A-Z]{3}) ([\d,.]+) in successful refunds, net sales were ([A-Z]{3}) ([\d,.]+)/i,
  );
  if (finding.domain === "SALES" && novamartSales) {
    return `From ${novamartSales[1]} to ${novamartSales[2]}, the store had ${novamartSales[3]} orders and ${novamartSales[4]} paid orders. Paid sales were ${novamartSales[5]} ${novamartSales[6]} before refunds and ${novamartSales[9]} ${novamartSales[10]} after refunds. This is sales, not profit.`;
  }

  const inventory = statement.match(
    /The latest stock snapshot \(([^)]+)\) has ([\d,]+) units across ([\d,]+) product and warehouse checks\. ([\d,]+) checks are at or below their reorder level, and ([\d,]+) purchase orders arrived late\.(.*)/i,
  );
  if (finding.domain === "INVENTORY" && inventory) {
    return `In the latest stock check on ${inventory[1]}, ${inventory[4]} product/warehouse checks were at or below their reorder levels, and ${inventory[5]} purchase orders arrived late.${inventory[6]} The dataset does not measure lost demand.`;
  }

  const novamartMarketing = statement.match(
    /Campaigns recorded ([\d,]+) impressions, ([\d,]+) clicks and ([\d,]+) conversions, spending ([A-Z]{3}) ([\d,.]+) for ([A-Z]{3}) ([\d,.]+) in attributed sales \(ROAS ([^)]+)\)\.(.*)/i,
  );
  if (finding.domain === "MARKETING" && novamartMarketing) {
    return `Campaigns had ${novamartMarketing[1]} views, ${novamartMarketing[2]} clicks and ${novamartMarketing[3]} conversions. They spent ${novamartMarketing[4]} ${novamartMarketing[5]}, with ${novamartMarketing[6]} ${novamartMarketing[7]} in sales linked to campaigns (ROAS ${novamartMarketing[8]}). Linked sales do not prove the campaign caused them.${novamartMarketing[9]}`;
  }

  const payments = statement.match(
    /There were ([\d,]+) payment attempts in this period; ([\d,]+) failed, a ([\d.]+|not available)% failure rate\. ([\d,]+) orders had more than one attempt\.(.*)/i,
  );
  if (finding.domain === "PAYMENTS" && payments) {
    return `${payments[1]} payments were attempted and ${payments[2]} failed (${payments[3]}%). ${payments[4]} orders had more than one attempt.${payments[5]} A failure reason alone cannot confirm the root cause.`;
  }

  const customerSignals = statement.match(
    /Customers opened ([\d,]+) support tickets and left ([\d,]+) reviews, with an average rating of ([\d.]+|not available) out of 5\. There were ([\d,]+) low-rated reviews and ([\d,]+) successful defective-product refunds totalling ([A-Z]{3}) ([\d,.]+)/i,
  );
  if (finding.domain === "SUPPORT" && customerSignals) {
    return `Customers sent ${customerSignals[1]} support tickets and left ${customerSignals[2]} reviews, averaging ${customerSignals[3]} out of 5. There were ${customerSignals[4]} low reviews and ${customerSignals[5]} successful defect refunds totalling ${customerSignals[6]} ${customerSignals[7]}.`;
  }

  const sales = statement.match(
    /recorded ([\d,]+) orders, ([\d,]+) delivered orders, and ([A-Z]{3}) ([\d,.]+) delivered item GMV/i,
  );
  if (finding.domain === "SALES" && sales) {
    return `There were ${sales[1]} orders, and ${sales[2]} were delivered. Sales from delivered items were ${sales[3]} ${sales[4]} after discounts, before costs.`;
  }

  const stock = statement.match(
    /contains ([\d,]+) inventory snapshots, ([\d,]+) zero-on-hand product\/warehouse snapshots, and ([\d,]+) source-reported unfulfilled demand units/i,
  );
  if (finding.domain === "INVENTORY" && stock) {
    return `The sample includes ${stock[1]} stock checks, with ${stock[2]} showing an item out of stock. The dataset does not measure unmet demand, so it cannot tell us how many sales may have been lost.`;
  }

  const simulatedStock = statement.match(
    /contains ([\d,]+) inventory snapshots, ([\d,]+) zero-on-hand product\/warehouse snapshots, and ([\d,]+) simulated unfulfilled-demand units/i,
  );
  if (finding.domain === "INVENTORY" && simulatedStock) {
    return `This run has ${simulatedStock[1]} inventory checks, including ${simulatedStock[2]} stockouts and ${simulatedStock[3]} modeled unfulfilled-demand units. These are simulation outputs, not verified lost sales.`;
  }

  const marketing = statement.match(
    /recorded ([\d,]+) impressions, ([\d,]+) clicks, ([\d,]+) conversions, ([A-Z]{3}) ([\d,.]+) spend, ([A-Z]{3}) ([\d,.]+) source-attributed revenue/i,
  );
  if (finding.domain === "MARKETING" && marketing) {
    return `Campaigns had ${marketing[1]} views and ${marketing[2]} clicks, leading to ${marketing[3]} conversions. They spent ${marketing[4]} ${marketing[5]}, and ${marketing[6]} ${marketing[7]} in sales were attributed to them. This attribution does not prove the campaigns caused those sales.`;
  }

  const support = statement.match(
    /has ([\d,]+) support tickets, ([\d,]+) product reviews \(average rating ([\d.]+)\/5\), and ([\d,]+) refunds totalling ([A-Z]{3}) ([\d,.]+); ([\d,]+) failed payment attempts; and ([\d,]+) discounted orders with ([A-Z]{3}) ([\d,.]+) discounts/i,
  );
  if (finding.domain === "SUPPORT" && support) {
    return `We saw ${support[1]} support requests and ${support[2]} reviews, averaging ${support[3]} out of 5. There were ${support[4]} refunds totalling ${support[5]} ${support[6]}, plus ${support[7]} failed payment attempts. ${support[8]} orders used discounts totalling ${support[9]} ${support[10]}.`;
  }

  const simulatedSupport = statement.match(
    /generated ([\d,]+) support ticket\(s\), ([\d,]+) review\(s\) \(average rating ([^)]+)\), and ([\d,]+) refund\(s\) totalling ([A-Z]{3}|currency units) ([\d,.]+); ([\d,]+) failed payment attempts; and ([\d,]+) discounted order\(s\) with ([A-Z]{3}|currency units) ([\d,.]+)/i,
  );
  if (finding.domain === "SUPPORT" && simulatedSupport) {
    return `This simulation generated ${simulatedSupport[1]} support ticket(s), ${simulatedSupport[2]} review(s) (average rating ${simulatedSupport[3]}), and ${simulatedSupport[4]} refund(s) totalling ${simulatedSupport[5]} ${simulatedSupport[6]}; ${simulatedSupport[7]} failed payment attempts and ${simulatedSupport[8]} discounted order(s) totalling ${simulatedSupport[9]} ${simulatedSupport[10]} in discounts.`;
  }

  return statement
    .replaceAll("novamart-synthetic-v1", "NovaMart sample data")
    .replaceAll("delivered item GMV", "sales from delivered items")
    .replaceAll("source-attributed revenue", "campaign-attributed revenue")
    .replaceAll("conversion per click", "conversions per click")
    .replaceAll("CTR", "click rate")
    .replaceAll("zero-on-hand product/warehouse snapshots", "out-of-stock checks")
    .replaceAll("source-reported unfulfilled demand units", "reported unmet demand")
    .replaceAll("simulated unfulfilled-demand units", "modeled unfulfilled-demand units")
    .replaceAll("The selected simulation run", "This sample");
}

function FindingVisuals({ finding }: { finding: InvestigationReport["findings"][number] }) {
  const rows = finding.metrics.filter((metric) =>
    ["delivered_category_sales", "delivered_product_sales", "refund_amount", "product_review_count", "product_average_rating", "delivered_monthly_sales", "delivered_yearly_sales"].includes(metric.metric_name),
  );
  if (!rows.length) return null;
  const metricName = rows[0].metric_name;
  if (metricName === "delivered_monthly_sales" || metricName === "delivered_yearly_sales") {
    const max = Math.max(...rows.map((item) => Number(item.value)), 1);
    return (
      <div className="sales-trend-chart" role="img" aria-label="Delivered item sales by month">
        {rows.map((item) => (
          <div className="sales-trend-row" key={item.dimensions.month || item.dimensions.year}>
            <span>{item.dimensions.month || item.dimensions.year}</span>
            <div className="sales-trend-track"><i style={{ width: `${Math.max(Number(item.value) / max * 100, 2)}%` }} /></div>
            <strong>{item.currency} {item.value}</strong>
            <small>{item.dimensions.orders} orders{item.dimensions.fully_covered === "True" ? " · full month" : item.dimensions.fully_covered === "False" ? " · partial month" : ""}</small>
          </div>
        ))}
      </div>
    );
  }
  const columns = metricName === "delivered_category_sales"
    ? ["category", "orders", "share_pct"]
    : metricName === "product_review_count" || metricName === "product_average_rating"
      ? ["product", "product_id"]
    : metricName === "refund_amount"
      ? ["product", "product_id", "category", "refund_count"]
      : ["product", "product_id", "category", "quantity", "orders", "share_pct"];
  return (
    <div className="answer-table-wrap">
      <table className="answer-table">
        <thead><tr><th>Rank</th>{columns.map((column) => <th key={column}>{column.replaceAll("_", " ")}</th>)}<th>{metricName === "product_review_count" ? "Review count" : metricName === "product_average_rating" ? "Average rating" : "Sales / refunds"}</th></tr></thead>
        <tbody>{rows.map((item, index) => (
          <tr key={`${item.metric_name}-${item.dimensions.product_id || item.dimensions.category}`}>
            <td>{index + 1}</td>
            {columns.map((column) => <td key={column}>{item.dimensions[column] || "—"}</td>)}
            <td>{metricName === "product_review_count" ? item.value : metricName === "product_average_rating" ? `${item.value}/5 · ${item.dimensions.review_count} reviews` : `${item.currency} ${item.value}`}{item.dimensions.share_pct ? ` (${item.dimensions.share_pct}%)` : ""}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function readableDomain(domain: string): string {
  return ({ SALES: "Sales", INVENTORY: "Stock", MARKETING: "Campaigns", PAYMENTS: "Payments", SUPPORT: "Customer feedback", MEMORY: "Incident memory", GENERAL: "General" } as Record<string, string>)[domain]
    || "Business update";
}

function agentActivityText(activity: InvestigationReport["agent_activity"][number]): string {
  const output = activity.output_summary;
  if (activity.agent_name === "SUPERVISOR") {
    const domains = Array.isArray(output.domains_routed) ? output.domains_routed.join(", ") : "no specialist domains";
    return `Routed the investigation to ${domains}.`;
  }
  if (activity.agent_name.endsWith("_AGENT")) {
    return `Returned ${String(output.finding_count ?? 0)} finding(s) with ${String(output.evidence_count ?? 0)} evidence reference(s).`;
  }
  if (activity.agent_name === "REFLECTION") {
    const missing = Array.isArray(output.missing_evidence) ? output.missing_evidence.length : 0;
    return `${output.sufficient_evidence ? "Evidence review complete" : `${missing} evidence gap(s) recorded`}. ${String(output.reason ?? "")}`;
  }
  if (activity.agent_name === "ROOT_CAUSE_ANALYSIS") {
    return `Assessed ${String(output.candidate_count ?? 0)} candidate cause(s).`;
  }
  if (activity.agent_name === "ACTION_PLANNING") {
    return `Prepared ${String(output.recommendation_count ?? 0)} recommendation(s); this step does not execute actions.`;
  }
  return activity.status.toLowerCase();
}

function readableCause(classification: string, cause: string): string {
  if (classification === "UNKNOWN") return "I can't confirm what caused this from the available data.";
  if (classification === "POSSIBLE_CONTRIBUTOR") return `One possible factor is: ${cause}`;
  if (classification === "SUPPORTED_ROOT_CAUSE") return `The evidence points to: ${cause}`;
  return cause;
}

function SimulationsPage() {
  const [scenarios, setScenarios] = useState<SimulationScenario[]>([]);
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [catalog, setCatalog] = useState<SimulationCatalog | null>(null);
  const [seed, setSeed] = useState(42);
  const [selectedScenario, setSelectedScenario] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [selectedRunId, setSelectedRunId] = useState("");
  const [selectedRun, setSelectedRun] = useState<SimulationRun | null>(null);
  const [runEvents, setRunEvents] = useState<SimulationEvent[]>([]);
  const [eventsLoading, setEventsLoading] = useState(false);
  const [eventsLoadingMore, setEventsLoadingMore] = useState(false);
  const [eventsError, setEventsError] = useState("");
  const [eventsReloadKey, setEventsReloadKey] = useState(0);

  const load = useCallback(async () => {
    setError("");
    try {
      const [scenarioResult, runResult, catalogResult] = await Promise.all([
        apiRequest<SimulationScenario[]>("/simulations/scenarios"),
        apiRequest<SimulationRun[]>("/simulations/runs"),
        apiRequest<SimulationCatalog>("/simulations/catalog"),
      ]);
      setScenarios(scenarioResult);
      setRuns(runResult);
      setCatalog(catalogResult);
      setSelectedScenario((current) => current || scenarioResult[0]?.id || "");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Simulation data could not be loaded.");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!selectedRunId) {
      setSelectedRun(null);
      setRunEvents([]);
      return;
    }

    let active = true;
    setEventsLoading(true);
    setEventsError("");
    setSelectedRun(null);
    setRunEvents([]);
    Promise.all([
      apiRequest<SimulationRun>(`/simulations/runs/${selectedRunId}`),
      apiRequest<SimulationEvent[]>(`/simulations/runs/${selectedRunId}/events?limit=100&offset=0`),
    ])
      .then(([run, events]) => {
        if (!active) return;
        setSelectedRun(run);
        setRunEvents(events);
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setEventsError(reason instanceof Error ? reason.message : "Run events could not be loaded.");
      })
      .finally(() => {
        if (active) setEventsLoading(false);
      });

    return () => { active = false; };
  }, [selectedRunId, eventsReloadKey]);

  const loadMoreRunEvents = async () => {
    if (!selectedRunId) return;
    setEventsLoadingMore(true);
    setEventsError("");
    try {
      const page = await apiRequest<SimulationEvent[]>(
        `/simulations/runs/${selectedRunId}/events?limit=100&offset=${runEvents.length}`,
      );
      setRunEvents((events) => [...events, ...page]);
    } catch (reason) {
      setEventsError(reason instanceof Error ? reason.message : "More run events could not be loaded.");
    } finally {
      setEventsLoadingMore(false);
    }
  };

  const createStarterScenario = async () => {
    setBusy(true);
    setError("");
    setNotice("");
    const stamp = new Date().toISOString().slice(0, 10).replaceAll("-", "");
    try {
      const sourceProduct = catalog?.products[0];
      if (!catalog?.available || !sourceProduct) {
        throw new Error("Load the NovaMart dataset before creating a linked scenario.");
      }
      const stockLocation = sourceProduct.stock_locations[0];
      const sourceCampaign = catalog.campaigns[0];
      const scenario = await apiRequest<SimulationScenario>("/simulations/scenarios", {
        method: "POST",
        body: JSON.stringify({
          scenario_key: `starter-${stamp}-${Math.floor(Math.random() * 10_000)}`,
          name: `Stock pressure: ${sourceProduct.name}`,
          description: "A deterministic what-if scenario linked to NovaMart product, warehouse, and campaign records.",
          scenario_version: "v1",
          configuration: {
            start_date: new Date().toISOString().slice(0, 10),
            duration_days: 7,
            currency: catalog.currency,
            products: [{ product_key: `novamart-${sourceProduct.id}`, source_product_id: sourceProduct.id, source_warehouse_id: stockLocation?.warehouse_id ?? null, unit_price: sourceProduct.price, opening_stock: stockLocation?.quantity_on_hand ?? 24, reorder_level: stockLocation?.reorder_level ?? 8, max_daily_demand: 9 }],
            campaigns: sourceCampaign ? [{ campaign_key: `novamart-${sourceCampaign.id}`, source_campaign_id: sourceCampaign.id, channel: sourceCampaign.channel, daily_impressions: 1600, click_rate_bps: 850, conversion_rate_bps: 600, spend_per_day: "35.00", pause_on_day: 3 }] : [],
            tickets_per_day: 1,
            support_categories: ["delivery", "quality", "refund"],
          },
        }),
      });
      setScenarios((items) => [scenario, ...items]);
      setSelectedScenario(scenario.id);
      setNotice("Scenario version created. Its configuration is immutable; create a new version to change it.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Scenario could not be created.");
    } finally {
      setBusy(false);
    }
  };

  const createRun = async () => {
    if (!selectedScenario) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const run = await apiRequest<SimulationRun>("/simulations/runs", {
        method: "POST",
        body: JSON.stringify({ scenario_id: selectedScenario, seed }),
      });
      setRuns((items) => [run, ...items]);
      setSelectedRunId(run.id);
      setNotice(`Run completed with ${run.event_count.toLocaleString()} isolated simulated events.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Simulation run could not be created.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeading eyebrow="SIMULATION LAB" title="Test a scenario safely." description="Build reproducible synthetic operations data without changing historical records." action={<span className="data-badge simulated-badge">SIMULATED ONLY</span>} />
      <div className="simulation-disclaimer"><span>✳</span><div><strong>Isolated by design</strong><p>Each run has its own seed, event lineage and scenario version. NovaMart records are synthetic and stay isolated from historical records.</p></div></div>
      {error && <div className="inline-error page-error">{error}</div>}
      {notice && <div className="notice-bar page-notice"><span>✓</span>{notice}</div>}
      <div className="simulation-grid">
        <section className="surface-card scenario-card">
          <div className="section-title"><div><span className="eyebrow">SCENARIO CONTROL</span><h2>Scenario versions</h2></div><span className="soft-count">{scenarios.length} total</span></div>
          {scenarios.length === 0 ? (
            <div className="scenario-empty"><div className="scenario-empty-icon">◇</div><strong>No scenarios created yet</strong><p>Create a starter scenario to generate a controlled test dataset.</p></div>
          ) : (
            <>
              <label className="field-label" htmlFor="scenario-select">Choose a version</label>
              <select id="scenario-select" className="form-select" value={selectedScenario} onChange={(event) => setSelectedScenario(event.target.value)}>
                {scenarios.map((scenario) => <option key={scenario.id} value={scenario.id}>{scenario.name} · {scenario.scenario_version}</option>)}
              </select>
              {scenarios.find((scenario) => scenario.id === selectedScenario) && <p className="scenario-description">{scenarios.find((scenario) => scenario.id === selectedScenario)?.description}</p>}
            </>
          )}
          <div className="scenario-actions">
            <button className="secondary-button" onClick={() => void createStarterScenario()} disabled={busy}>＋ Create starter version</button>
          </div>
          <div className="divider" />
          <div className="section-title compact-title"><div><span className="eyebrow">REPRODUCIBILITY</span><h3>Run controls</h3></div></div>
          <label className="field-label" htmlFor="seed">Random seed</label>
          <div className="seed-row"><input id="seed" type="number" min={0} max={2147483647} value={seed} onChange={(event) => setSeed(Number(event.target.value))} /><span>Same version + seed → same structured events</span></div>
          <button className="primary-button run-button" disabled={busy || !selectedScenario} onClick={() => void createRun()}>{busy ? "Working…" : "Generate isolated run"}<span>→</span></button>
        </section>
        <section className="surface-card run-card">
          <div className="section-title"><div><span className="eyebrow">RUN HISTORY</span><h2>Simulation runs</h2></div><button className="icon-button" onClick={() => void load()} aria-label="Refresh runs">↻</button></div>
          {runs.length === 0 ? <div className="runs-empty">No runs yet. A new run will appear here with its event count and generator version.</div> : (
            <div className="run-list">
              {runs.map((run) => (
                <article key={run.id} className="run-row">
                  <div className="run-status-icon">✓</div>
                  <div className="run-info"><strong>{scenarios.find((item) => item.id === run.scenario_id)?.name || "Simulation scenario"}</strong><span>Seed {run.seed} <b>·</b> {run.scenario_version} <b>·</b> {run.generator_version}</span><small className="run-id">Run ID {run.id}</small><small className="run-coverage">{simulationCoverageLabel(run)}</small><small>Contains: {simulationDomainLabels(run).join(", ") || "No recognized business events"}</small><small>{run.created_at ? new Date(run.created_at).toLocaleString() : "Recently completed"}</small></div>
                  <div className="run-event-count"><strong>{run.event_count}</strong><span>events</span></div>
                  <button
                    className="run-inspect-button"
                    onClick={() => setSelectedRunId((current) => current === run.id ? "" : run.id)}
                    aria-expanded={selectedRunId === run.id}
                  >
                    {selectedRunId === run.id ? "Hide" : "Inspect"}
                  </button>
                </article>
              ))}
            </div>
          )}
          <div className="run-domain-legend"><span><i className="legend-dot inventory-dot" />Inventory</span><span><i className="legend-dot campaign-dot" />Campaign</span><span><i className="legend-dot support-dot" />Support</span></div>
        </section>
      </div>
      {selectedRunId && (
        <section className="surface-card run-events-card" aria-live="polite">
          <div className="section-title">
            <div>
              <span className="eyebrow">RUN EVENT LOG</span>
              <h2>{scenarios.find((item) => item.id === selectedRun?.scenario_id)?.name || "Simulation run"}</h2>
            </div>
            <div className="run-events-actions">
              {selectedRun && <span className="soft-count">{runEvents.length} of {selectedRun.event_count} events</span>}
              <button className="icon-button" onClick={() => setEventsReloadKey((key) => key + 1)} aria-label="Refresh run events">↻</button>
            </div>
          </div>
          <p className="run-events-id">Run ID <code>{selectedRunId}</code></p>
          {eventsError && <div className="inline-error page-error">{eventsError}</div>}
          {eventsLoading ? <div className="runs-empty compact-empty">Loading run events…</div> : runEvents.length === 0 ? (
            <div className="runs-empty compact-empty">{eventsError ? "Run events are unavailable." : "This run has no events."}</div>
          ) : (
            <>
              <div className="run-event-list">
                {runEvents.map((event) => {
                  const isActionEvent = typeof event.payload.action_proposal_id === "string";
                  return (
                    <article className="run-event-row" key={event.id}>
                      <div className="run-event-heading">
                        <strong>{event.event_type}</strong>
                        {isActionEvent && <span className="run-action-badge">Approved action</span>}
                        <time dateTime={event.occurred_at}>{new Date(event.occurred_at).toLocaleString()}</time>
                      </div>
                      <div className="run-event-meta">
                        <span>Entity <code>{event.entity_key}</code></span>
                        <span>Key <code>{event.event_key}</code></span>
                        {isActionEvent && <span>Proposal <code>{String(event.payload.action_proposal_id)}</code></span>}
                      </div>
                      <details className="run-event-payload">
                        <summary>{isActionEvent ? "Inspect action result" : "View event payload"}</summary>
                        <pre>{JSON.stringify(event.payload, null, 2)}</pre>
                      </details>
                    </article>
                  );
                })}
              </div>
              {selectedRun && runEvents.length < selectedRun.event_count && (
                <button className="secondary-button run-events-more" onClick={() => void loadMoreRunEvents()} disabled={eventsLoadingMore}>
                  {eventsLoadingMore ? "Loading…" : "Load more events"}
                </button>
              )}
            </>
          )}
        </section>
      )}
    </>
  );
}

interface ActionProposalView {
  id: string;
  simulation_run_id: string;
  action_type: string;
  payload: Record<string, unknown>;
  payload_hash: string;
  version: number;
  status: string;
  proposed_by: string;
  expires_at: string | null;
  created_at: string | null;
  completed_at: string | null;
  failure_category: string | null;
  approvals: Array<{
    approver_id: string;
    decision: string;
    comment: string | null;
    decided_at: string;
  }>;
}

const actionTypes = [
  { value: "RESTOCK_PRODUCT", label: "Restock a product", help: "Add units to a product in this simulation run." },
  { value: "PAUSE_CAMPAIGN", label: "Pause a campaign", help: "Record a pause event for a campaign included in this run." },
  { value: "UPDATE_REORDER_LEVEL", label: "Update a reorder level", help: "Change the simulated stock threshold for a product." },
  { value: "CREATE_SUPPORT_TICKET", label: "Create a support ticket", help: "Add a generated support ticket to this run." },
  { value: "APPLY_SIMULATED_DISCOUNT", label: "Apply a simulated discount", help: "Add a run-scoped discount for one or more products and dates." },
] as const;

function addDaysToDateOnly(value: string, days: number): string {
  if (!value) return "";
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
}

function ActionsPage({ user }: { user: CurrentUser }) {
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [scenarios, setScenarios] = useState<SimulationScenario[]>([]);
  const [catalog, setCatalog] = useState<SimulationCatalog | null>(null);
  const [proposals, setProposals] = useState<ActionProposalView[]>([]);
  const [runId, setRunId] = useState("");
  const [actionType, setActionType] = useState<string>(actionTypes[0].value);
  const [reason, setReason] = useState("");
  const [productKey, setProductKey] = useState("");
  const [campaignKey, setCampaignKey] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [reorderLevel, setReorderLevel] = useState("8");
  const [supportCategory, setSupportCategory] = useState("delivery");
  const [ticketDescription, setTicketDescription] = useState("");
  const [ticketPriority, setTicketPriority] = useState("NORMAL");
  const [discountProductKeys, setDiscountProductKeys] = useState<string[]>([]);
  const [discountType, setDiscountType] = useState("PERCENTAGE");
  const [discountValue, setDiscountValue] = useState("10");
  const [discountStart, setDiscountStart] = useState("");
  const [discountEnd, setDiscountEnd] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [statusPollAttempts, setStatusPollAttempts] = useState(0);

  const load = useCallback(async () => {
    setStatusPollAttempts(0);
    setError("");
    try {
      const [runRows, scenarioRows, catalogResult, proposalRows] = await Promise.all([
        apiRequest<SimulationRun[]>("/simulations/runs"),
        apiRequest<SimulationScenario[]>("/simulations/scenarios"),
        apiRequest<SimulationCatalog>("/simulations/catalog"),
        apiRequest<ActionProposalView[]>("/action-proposals"),
      ]);
      const completedRuns = runRows.filter((run) => run.status === "COMPLETED");
      setRuns(completedRuns);
      setScenarios(scenarioRows);
      setCatalog(catalogResult);
      setRunId((current) => completedRuns.some((run) => run.id === current)
        ? current
        : completedRuns[0]?.id || "");
      setProposals(proposalRows);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Action proposals could not be loaded.");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    const waitingForExecution = proposals.some((proposal) =>
      ["APPROVED", "EXECUTING"].includes(proposal.status),
    );
    if (!waitingForExecution) {
      if (statusPollAttempts > 0) setStatusPollAttempts(0);
      return;
    }
    if (statusPollAttempts >= 30) return;
    const timer = window.setTimeout(() => {
      setStatusPollAttempts((attempts) => attempts + 1);
      void apiRequest<ActionProposalView[]>("/action-proposals")
        .then((latest) => {
          const completed = latest.find((proposal) => {
            const previous = proposals.find((item) => item.id === proposal.id);
            return previous && ["APPROVED", "EXECUTING"].includes(previous.status)
              && ["EXECUTED", "FAILED"].includes(proposal.status);
          });
          if (completed) {
            setNotice(completed.status === "EXECUTED"
              ? `${completed.action_type.replaceAll("_", " ")} executed in its simulation run.`
              : `Action execution failed${completed.failure_category ? ` (${completed.failure_category})` : ""}.`);
          }
          setProposals(latest);
        })
        .catch((reason: unknown) => {
          setError(reason instanceof Error ? reason.message : "Action status could not be refreshed.");
        });
    }, 1800);
    return () => window.clearTimeout(timer);
  }, [proposals, statusPollAttempts]);

  const selectedRun = runs.find((run) => run.id === runId);
  const selectedScenario = scenarios.find((scenario) => scenario.id === selectedRun?.scenario_id);
  const configuration = selectedScenario?.configuration;
  const products = configuration?.products ?? [];
  const campaigns = configuration?.campaigns ?? [];
  const usableProductKey = products.some((product) => product.product_key === productKey)
    ? productKey
    : products[0]?.product_key ?? "";
  const usableCampaignKey = campaigns.some((campaign) => campaign.campaign_key === campaignKey)
    ? campaignKey
    : campaigns[0]?.campaign_key ?? "";
  const selectedAction = actionTypes.find((item) => item.value === actionType) ?? actionTypes[0];
  const orderedProposals = [...proposals].sort((left, right) => {
    const priority = (status: string) => status === "PENDING_APPROVAL" ? 0 : status === "APPROVED" || status === "EXECUTING" ? 1 : 2;
    return priority(left.status) - priority(right.status);
  });
  const scenarioEndExclusive = configuration
    ? addDaysToDateOnly(configuration.start_date, configuration.duration_days)
    : "";
  const effectiveDiscountStart = discountStart || configuration?.start_date || "";
  const effectiveDiscountEnd = discountEnd || scenarioEndExclusive;
  const actionPayload: Record<string, unknown> | null = (() => {
    if (!runId || reason.trim().length < 3) return null;
    const common = { simulation_run_id: runId, reason: reason.trim() };
    if (actionType === "RESTOCK_PRODUCT" && usableProductKey && Number(quantity) > 0) {
      return { ...common, product_key: usableProductKey, quantity: Number(quantity) };
    }
    if (actionType === "PAUSE_CAMPAIGN" && usableCampaignKey) {
      return { ...common, campaign_key: usableCampaignKey };
    }
    if (actionType === "UPDATE_REORDER_LEVEL" && usableProductKey && Number(reorderLevel) >= 0) {
      return { ...common, product_key: usableProductKey, new_reorder_level: Number(reorderLevel) };
    }
    if (actionType === "CREATE_SUPPORT_TICKET" && supportCategory && ticketDescription.trim().length >= 8) {
      return {
        ...common,
        category: supportCategory,
        description: ticketDescription.trim(),
        priority: ticketPriority,
      };
    }
    if (actionType === "APPLY_SIMULATED_DISCOUNT") {
      const selectedProducts = products.map((product) => product.product_key)
        .filter((key) => discountProductKeys.includes(key));
      const amount = Number(discountValue);
      const datesValid = Boolean(effectiveDiscountStart && effectiveDiscountEnd
        && effectiveDiscountStart < effectiveDiscountEnd && configuration
        && effectiveDiscountStart >= configuration.start_date
        && effectiveDiscountEnd <= scenarioEndExclusive);
      const valueValid = amount > 0 && (discountType !== "PERCENTAGE" || amount <= 100);
      if (selectedProducts.length && datesValid && valueValid && configuration) {
        return {
          ...common,
          product_keys: selectedProducts,
          discount_type: discountType,
          value: amount,
          currency: configuration.currency,
          valid_from: effectiveDiscountStart,
          valid_until_exclusive: effectiveDiscountEnd,
        };
      }
    }
    return null;
  })();

  const submitDraft = async (proposal: ActionProposalView) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const submitted = await apiRequest<ActionProposalView>(`/action-proposals/${proposal.id}/submit`, { method: "POST" });
      setProposals((items) => items.map((item) => item.id === submitted.id ? submitted : item));
      setNotice("Proposal submitted for approval. A different authorized operator must approve it.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The draft could not be submitted.");
    } finally {
      setBusy(false);
    }
  };

  const createProposal = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!runId || !actionPayload) return;
    setBusy(true);
    setError("");
    setNotice("");
    let draft: ActionProposalView | null = null;
    try {
      const createdDraft = await apiRequest<ActionProposalView>("/action-proposals", {
        method: "POST",
        body: JSON.stringify({ action_type: actionType, payload: actionPayload }),
      });
      draft = createdDraft;
      setProposals((items) => [createdDraft, ...items]);
      const submitted = await apiRequest<ActionProposalView>(`/action-proposals/${createdDraft.id}/submit`, { method: "POST" });
      setProposals((items) => items.map((item) => item.id === submitted.id ? submitted : item));
      setNotice("Proposal submitted for approval. Execution will only write to this simulation run.");
    } catch (reason) {
      if (draft) setNotice("The draft was saved but submission failed. Retry submission from the proposal queue.");
      setError(reason instanceof Error ? reason.message : "The action proposal could not be submitted.");
    } finally {
      setBusy(false);
    }
  };

  const decide = async (item: ActionProposalView, decision: "approve" | "reject") => {
    setBusy(true);
    setError("");
    try {
      const result = await apiRequest<ActionProposalView>(`/action-proposals/${item.id}/${decision}`, {
        method: "POST",
        body: JSON.stringify({ version: item.version, payload_hash: item.payload_hash }),
      });
      setProposals((items) => items.map((candidate) => candidate.id === result.id ? result : candidate));
      setNotice(decision === "approve" ? "Approved. Temporal will execute the registered simulated adapter." : "Proposal rejected.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The decision could not be saved.");
    } finally {
      setBusy(false);
    }
  };

  const canReview = (item: ActionProposalView) => item.status === "PENDING_APPROVAL" && item.proposed_by !== user.id;
  const displayProduct = (product: NonNullable<SimulationScenario["configuration"]>["products"][number]) => {
    const source = catalog?.products.find((item) => item.id === product.source_product_id);
    const stock = source?.stock_locations.find((location) => location.warehouse_id === product.source_warehouse_id);
    const readableName = source?.name ?? product.product_key;
    return `${readableName} · key ${product.product_key}${stock ? ` · stock ${stock.quantity_on_hand}, reorder at ${stock.reorder_level}` : ""}`;
  };

  return (
    <>
      <PageHeading eyebrow="SIMULATED ACTIONS" title="Propose a controlled operation." description="Every action targets a completed simulation run, requires a separate approver, and is recorded in the audit trail." action={<span className="data-badge simulated-badge">SIMULATED ONLY</span>} />
      {error && <div className="inline-error page-error">{error}</div>}
      {notice && <div className="notice-bar page-notice"><span>✓</span>{notice}</div>}
      {statusPollAttempts >= 30 && proposals.some((proposal) => ["APPROVED", "EXECUTING"].includes(proposal.status)) && (
        <div className="inline-error page-error">Execution is still pending. Automatic checks paused; refresh the queue or check the Temporal worker.</div>
      )}
      <div className="simulation-grid">
        <section className="surface-card action-form-card">
          <div className="section-title"><div><span className="eyebrow">NEW PROPOSAL</span><h2>Action details</h2></div></div>
          {runs.length === 0 ? <div className="runs-empty">Create a completed simulation run before proposing an action.</div> : (
            <form onSubmit={(event) => void createProposal(event)}>
              <label className="field-label" htmlFor="action-run">Completed simulation run</label>
              <select id="action-run" className="form-select" value={runId} onChange={(event) => {
                setRunId(event.target.value);
                setProductKey("");
                setCampaignKey("");
                setDiscountProductKeys([]);
                setDiscountStart("");
                setDiscountEnd("");
              }}>
                {runs.map((run) => {
                  const scenario = scenarios.find((item) => item.id === run.scenario_id);
                  return <option key={run.id} value={run.id}>{scenario?.name ?? "Simulation run"} · {simulationCoverageLabel(run)} · seed {run.seed} · run {run.id.slice(0, 8)}</option>;
                })}
              </select>
              {selectedRun && <small className="action-field-help">Run ID {selectedRun.id} is selected automatically; you do not need to copy it into the payload.</small>}
              <label className="field-label" htmlFor="action-type">Allowlisted action type</label>
              <select id="action-type" className="form-select" value={actionType} onChange={(event) => setActionType(event.target.value)}>
                {actionTypes.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}
              </select>
              <p className="scenario-description action-type-help">{selectedAction.help} The product and campaign choices below come from this run.</p>

              {(actionType === "RESTOCK_PRODUCT" || actionType === "UPDATE_REORDER_LEVEL") && (
                <>
                  <label className="field-label" htmlFor="action-product">Product in this run</label>
                  <select id="action-product" className="form-select" value={usableProductKey} onChange={(event) => setProductKey(event.target.value)} required disabled={!products.length}>
                    {products.map((product) => <option key={product.product_key} value={product.product_key}>{displayProduct(product)}</option>)}
                  </select>
                  {!products.length && <small className="inline-error">This run has no configured products. Create a product-linked simulation run first.</small>}
                  {actionType === "RESTOCK_PRODUCT" ? (
                    <>
                      <label className="field-label" htmlFor="action-quantity">Units to add</label>
                      <input id="action-quantity" className="action-entry" type="number" min="1" max="1000000" step="1" value={quantity} onChange={(event) => setQuantity(event.target.value)} required />
                    </>
                  ) : (
                    <>
                      <label className="field-label" htmlFor="action-reorder-level">New reorder level (units)</label>
                      <input id="action-reorder-level" className="action-entry" type="number" min="0" max="1000000" step="1" value={reorderLevel} onChange={(event) => setReorderLevel(event.target.value)} required />
                    </>
                  )}
                </>
              )}

              {actionType === "PAUSE_CAMPAIGN" && (
                <>
                  <label className="field-label" htmlFor="action-campaign">Campaign in this run</label>
                  <select id="action-campaign" className="form-select" value={usableCampaignKey} onChange={(event) => setCampaignKey(event.target.value)} required disabled={!campaigns.length}>
                    {campaigns.map((campaign) => {
                      const source = catalog?.campaigns.find((item) => item.id === campaign.source_campaign_id);
                      return <option key={campaign.campaign_key} value={campaign.campaign_key}>{source?.name ?? campaign.campaign_key} · {campaign.channel} · key {campaign.campaign_key}</option>;
                    })}
                  </select>
                  {!campaigns.length && <small className="inline-error">This run has no configured campaigns. Choose a campaign-linked run or select another action.</small>}
                </>
              )}

              {actionType === "CREATE_SUPPORT_TICKET" && (
                <>
                  <label className="field-label" htmlFor="action-category">Ticket category</label>
                  <select id="action-category" className="form-select" value={supportCategory} onChange={(event) => setSupportCategory(event.target.value)}>
                    {(configuration?.support_categories.length ? configuration.support_categories : ["delivery", "quality", "refund"]).map((category) => <option key={category} value={category}>{category}</option>)}
                  </select>
                  <label className="field-label" htmlFor="action-ticket-description">What is the issue?</label>
                  <textarea id="action-ticket-description" className="action-entry action-entry-textarea" minLength={8} maxLength={1000} value={ticketDescription} onChange={(event) => setTicketDescription(event.target.value)} placeholder="Describe the simulated customer issue (at least 8 characters)." required />
                  <label className="field-label" htmlFor="action-ticket-priority">Priority</label>
                  <select id="action-ticket-priority" className="form-select" value={ticketPriority} onChange={(event) => setTicketPriority(event.target.value)}>
                    <option value="LOW">Low</option><option value="NORMAL">Normal</option><option value="HIGH">High</option>
                  </select>
                </>
              )}

              {actionType === "APPLY_SIMULATED_DISCOUNT" && (
                <>
                  <label className="field-label" htmlFor="action-discount-products">Products to discount</label>
                  <select id="action-discount-products" className="form-select action-multi-select" multiple value={discountProductKeys} onChange={(event) => setDiscountProductKeys(Array.from(event.target.selectedOptions, (option) => option.value))} required disabled={!products.length}>
                    {products.map((product) => <option key={product.product_key} value={product.product_key}>{displayProduct(product)}</option>)}
                  </select>
                  <small className="action-field-help">Use Ctrl (Windows) or Command (Mac) to select multiple products.</small>
                  <label className="field-label" htmlFor="action-discount-type">Discount type</label>
                  <select id="action-discount-type" className="form-select" value={discountType} onChange={(event) => setDiscountType(event.target.value)}><option value="PERCENTAGE">Percentage</option><option value="FIXED">Fixed amount</option></select>
                  <label className="field-label" htmlFor="action-discount-value">Discount value {discountType === "PERCENTAGE" ? "(1–100%)" : `(${configuration?.currency ?? "currency"})`}</label>
                  <input id="action-discount-value" className="action-entry" type="number" min="0.01" max={discountType === "PERCENTAGE" ? "100" : undefined} step="0.01" value={discountValue} onChange={(event) => setDiscountValue(event.target.value)} required />
                  <label className="field-label" htmlFor="action-discount-start">Valid from</label>
                  <input id="action-discount-start" className="action-entry" type="date" min={configuration?.start_date} max={addDaysToDateOnly(scenarioEndExclusive, -1) || undefined} value={effectiveDiscountStart} onChange={(event) => setDiscountStart(event.target.value)} required />
                  <label className="field-label" htmlFor="action-discount-end">Valid until (exclusive)</label>
                  <input id="action-discount-end" className="action-entry" type="date" min={effectiveDiscountStart || configuration?.start_date} max={scenarioEndExclusive || undefined} value={effectiveDiscountEnd} onChange={(event) => setDiscountEnd(event.target.value)} required />
                  <small className="action-field-help">Dates must fall inside the selected run: {configuration?.start_date} to {scenarioEndExclusive} (end date exclusive).</small>
                </>
              )}

              <label className="field-label" htmlFor="action-reason">Reason for this action</label>
              <textarea id="action-reason" className="action-entry action-entry-textarea" minLength={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Explain why you are proposing this simulated action." required />
              <details className="action-payload-preview">
                <summary>Preview generated JSON</summary>
                <pre>{actionPayload ? JSON.stringify(actionPayload, null, 2) : "Complete the required fields above. The run ID, product/campaign key, and currency are filled from the selected run."}</pre>
              </details>
              <p className="scenario-description">The app builds and validates the JSON for you. The proposal is versioned and hashed; the other reviewer approves this exact payload. This changes simulation data only.</p>
              <button className="primary-button run-button" disabled={busy || !runId || !actionPayload}>{busy ? "Submitting…" : "Submit for approval"}<span>→</span></button>
            </form>
          )}
        </section>
        <section className="surface-card run-card">
          <div className="section-title"><div><span className="eyebrow">APPROVAL QUEUE</span><h2>Action proposals</h2></div><button className="icon-button" onClick={() => void load()} aria-label="Refresh proposals">↻</button></div>
          {proposals.length === 0 ? <div className="runs-empty">No proposals yet. Submitted actions appear here for review.</div> : (
            <div className="action-proposal-list">
              {orderedProposals.map((item) => (
                <article className="action-proposal" key={item.id}>
                  <div className="action-proposal-heading"><strong>{item.action_type.replaceAll("_", " ")}</strong><span className={`data-badge ${item.status === "PENDING_APPROVAL" ? "historical-badge" : "simulated-badge"}`}>{item.status}</span></div>
                  <code>Run {item.simulation_run_id}</code>
                  <pre>{JSON.stringify(item.payload, null, 2)}</pre>
                  <small>Version {item.version} · SHA-256 {item.payload_hash.slice(0, 12)}…</small>
                  {item.approvals.map((approval) => (
                    <small className="action-approval-info" key={`${approval.approver_id}-${approval.decision}`}>
                      {approval.decision === "APPROVE" ? "Approved" : "Rejected"} by operator {approval.approver_id.slice(0, 8)} · {new Date(approval.decided_at).toLocaleString()}
                    </small>
                  ))}
                  {["APPROVED", "EXECUTING"].includes(item.status) && <small className="action-approval-info">Waiting for the simulation worker to finish; this status refreshes automatically.</small>}
                  {item.failure_category && <small className="action-failure-info">Execution failure: {item.failure_category}</small>}
                  {item.status === "DRAFT" && <div className="action-review-buttons"><button className="secondary-button" disabled={busy} onClick={() => void submitDraft(item)}>Retry submission</button></div>}
                  {canReview(item) && <div className="action-review-buttons"><button className="secondary-button" disabled={busy} onClick={() => void decide(item, "reject")}>Reject</button><button className="primary-button" disabled={busy} onClick={() => void decide(item, "approve")}>Approve</button></div>}
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </>
  );
}

function MemoryPage() {
  const [incidents, setIncidents] = useState<IncidentHistoryItem[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [retryingIncidentId, setRetryingIncidentId] = useState<string | null>(null);

  const refreshIncidents = useCallback(async () => {
    setError("");
    setLoading(true);
    try {
      const result = await apiRequest<IncidentHistoryItem[]>("/incidents");
      setIncidents(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Incident history could not be refreshed.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshIncidents();
  }, [refreshIncidents]);

  const retryIndexing = async (incident: IncidentHistoryItem) => {
    if (!incident.learning_document_id) return;
    setRetryingIncidentId(incident.id);
    setNotice("");
    setError("");
    try {
      await apiRequest<void>(`/incidents/learning-documents/${incident.learning_document_id}/index`, { method: "POST" });
      await refreshIncidents();
      setNotice(`Incident "${incident.title}" is indexed for similarity search.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Incident memory indexing could not be retried.");
    } finally {
      setRetryingIncidentId(null);
    }
  };

  return (
    <>
      <PageHeading eyebrow="LONG-TERM MEMORY" title="Incident history" description="Review what was learned before and whether an outcome was measured." action={<button className="secondary-button" onClick={() => void refreshIncidents()} disabled={loading}>Refresh incidents</button>} />
      {error && <div className="inline-error page-error">{error}</div>}
      {notice && <div className="notice-bar page-notice">{notice}</div>}
      {loading && incidents.length === 0 ? <LoadingPanel label="Loading incident history…" /> : incidents.length === 0 && !error ? (
        <section className="surface-card empty-state-card">
          <h2>No incidents saved yet</h2>
          <p>Save a completed investigation from Assistant to add its evidence and outcome status here.</p>
        </section>
      ) : incidents.length > 0 ? (
        <div className="memory-list">
          {incidents.map((incident) => (
            <article className="surface-card memory-card" key={incident.id}>
              <div className="section-title">
                <div><span className="eyebrow">{incident.severity} · {incident.status}</span><h2>{incident.title}</h2></div>
                <span className="soft-count">{incident.root_cause_classification}</span>
              </div>
              <p>{incident.summary}</p>
              {incident.root_cause_summary && <p><strong>Assessment:</strong> {incident.root_cause_summary}</p>}
              <div className="memory-tags">{incident.domains.map((domain) => <span key={domain}>{domain}</span>)}{incident.record_origins.map((origin) => <span key={origin}>{origin}</span>)}</div>
              <div className={`memory-index-status memory-index-${(incident.indexing_status ?? "PENDING").toLowerCase()}`}>
                <span>Search index: {incident.indexing_status ?? "PENDING"}{incident.learning_version ? ` · version ${incident.learning_version}` : ""}</span>
                {incident.indexing_status === "FAILED" && incident.learning_document_id && (
                  <button className="secondary-button" onClick={() => void retryIndexing(incident)} disabled={retryingIncidentId === incident.id}>
                    {retryingIncidentId === incident.id ? "Retrying…" : "Retry indexing"}
                  </button>
                )}
              </div>
              <div className="outcome-list">
                {incident.outcomes.map((outcome, index) => (
                  <div key={`${outcome.status}-${index}`}><strong>{outcome.status === "MEASURED" ? "Measured outcome" : "Outcome not measured"}</strong><span>{outcome.measured_outcome ? JSON.stringify(outcome.measured_outcome) : "No improvement is claimed without a recorded measurement."}</span></div>
                ))}
              </div>
              <MeasuredOutcomeForm incidentId={incident.id} onSaved={async (indexingStatus) => {
                await refreshIncidents();
                setNotice(indexingStatus === "INDEXED"
                  ? `Measured outcome recorded and indexed for "${incident.title}".`
                  : `Measured outcome recorded for "${incident.title}", but semantic indexing failed. The PostgreSQL record is retained.`);
              }} />
              <small>{incident.period_start && incident.period_end ? `${incident.period_start} to ${incident.period_end} · ` : ""}{incident.created_at ? new Date(incident.created_at).toLocaleString() : ""}</small>
            </article>
          ))}
        </div>
      ) : null}
    </>
  );
}

function MeasuredOutcomeForm({ incidentId, onSaved }: { incidentId: string; onSaved: (indexingStatus: string) => Promise<void> }) {
  const [metric, setMetric] = useState("");
  const [value, setValue] = useState("");
  const [unit, setUnit] = useState("");
  const [evidenceId, setEvidenceId] = useState("");
  const [evidenceDescription, setEvidenceDescription] = useState("");
  const [measuredAt, setMeasuredAt] = useState(() => {
    const now = new Date();
    return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await apiRequest<{ indexing_status: string }>(`/incidents/${incidentId}/outcomes`, {
        method: "POST",
        body: JSON.stringify({
          measured_outcome: { metric: metric.trim(), value: value.trim(), unit: unit.trim() },
          evidence_refs: [{ evidence_id: evidenceId.trim(), description: evidenceDescription.trim() }],
          measured_at: new Date(measuredAt).toISOString(),
        }),
      });
      await onSaved(result.indexing_status);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The outcome could not be saved.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="measured-outcome-editor">
      <summary>Record measured outcome</summary>
      <p>Use a measured result and an evidence ID from the report or source record. Recording this does not prove the action caused the result.</p>
      <form onSubmit={(event) => void submit(event)}>
        <label>Metric<input className="form-input" required maxLength={100} placeholder="net revenue" value={metric} onChange={(event) => setMetric(event.target.value)} /></label>
        <label>Measured value<input className="form-input" required maxLength={100} placeholder="187417.60" value={value} onChange={(event) => setValue(event.target.value)} /></label>
        <label>Unit<input className="form-input" required maxLength={50} placeholder="INR" value={unit} onChange={(event) => setUnit(event.target.value)} /></label>
        <label>Evidence ID<input className="form-input" required maxLength={200} placeholder="Copy an Evidence ID from supporting details" value={evidenceId} onChange={(event) => setEvidenceId(event.target.value)} /></label>
        <label>Evidence note<input className="form-input" maxLength={500} placeholder="Source report, date range, or record reference" value={evidenceDescription} onChange={(event) => setEvidenceDescription(event.target.value)} /></label>
        <label>Measured at<input className="form-input" type="datetime-local" required value={measuredAt} onChange={(event) => setMeasuredAt(event.target.value)} /></label>
        {error && <small className="inline-error">{error}</small>}
        <button className="secondary-button" disabled={busy}>{busy ? "Saving outcome…" : "Save measured outcome"}</button>
      </form>
    </details>
  );
}

function UsersPage() {
  const [users, setUsers] = useState<CurrentUser[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    void apiRequest<{ items: CurrentUser[] }>("/users?limit=100&offset=0")
      .then((result) => { if (active) setUsers(result.items); })
      .catch((reason: unknown) => { if (active) setError(reason instanceof Error ? reason.message : "Team access could not be loaded."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  return (
    <>
      <PageHeading eyebrow="ACCESS CONTROL" title="Team access" description="Review accounts and role assignments for this workspace." />
      {error ? <ErrorPanel message={error} /> : loading ? <LoadingPanel label="Loading team access…" /> : (
        <section className="surface-card users-card">
          <div className="section-title"><div><span className="eyebrow">WORKSPACE MEMBERS</span><h2>{users.length} accounts</h2></div><span className="data-badge historical-badge">ADMIN ONLY</span></div>
          <div className="users-table-wrap"><table className="users-table"><thead><tr><th>MEMBER</th><th>ROLE</th><th>STATUS</th></tr></thead><tbody>
            {users.map((item) => <tr key={item.id}><td><div className="table-member"><div className="user-avatar">{item.display_name.slice(0, 1).toUpperCase()}</div><div><strong>{item.display_name}</strong><span>{item.email}</span></div></div></td><td><span className="role-pill">{roleLabels[item.role]}</span></td><td><span className={`account-status ${item.is_active ? "active-status" : "inactive-status"}`}><i />{item.is_active ? "Active" : "Inactive"}</span></td></tr>)}
          </tbody></table></div>
        </section>
      )}
    </>
  );
}

function LoadingPanel({ label }: { label: string }) {
  return <div className="loading-panel"><span className="spinner" />{label}</div>;
}

function ErrorPanel({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="error-panel"><div><strong>We couldn’t load this view.</strong><span>{message}</span></div>{retry && <button className="secondary-button" onClick={retry}>Try again</button>}</div>;
}

export default App;
