import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import {
  apiRequest,
  type ConversationMessage,
  type ConversationSummary,
  type CurrentUser,
  type DashboardOverview,
  type InvestigationReport,
  type InvestigationStatus,
  type SimulationRun,
  type SimulationScenario,
  type UserRole,
  login,
  logout,
  restoreSession,
} from "./lib/api";

type Route = "/" | "/assistant" | "/simulations" | "/actions" | "/users";
type SessionState = "loading" | "anonymous" | "authenticated";

const roleLabels: Record<UserRole, string> = {
  ADMIN: "Administrator",
  OPS_MANAGER: "Operations manager",
  ANALYST: "Analyst",
};

function routeFromLocation(): Route {
  const path = window.location.pathname;
  if (path === "/assistant" || path === "/simulations" || path === "/actions" || path === "/users") return path;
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
    : (route === "/simulations" || route === "/actions") && user.role === "ANALYST"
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
  const [data, setData] = useState<DashboardOverview | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setData(await apiRequest<DashboardOverview>("/dashboard/overview"));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The dashboard could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  return (
    <>
      <PageHeading
        eyebrow="BUSINESS OVERVIEW"
        title="Good operations start with a clear view."
        description="A source-aware snapshot of commerce performance and operational coverage."
        action={<button className="secondary-button" onClick={() => void load()} disabled={loading}>↻ <span>Refresh</span></button>}
      />
      <div className="overview-toolbar">
        <div className="filter-chip"><span className="filter-label">DATA MODE</span><strong>Historical</strong><span className="chip-caret">⌄</span></div>
        <div className="filter-chip"><span className="filter-label">PERIOD</span><strong>{data?.period.start_date ? `${data.period.start_date} – ${data.period.end_date_exclusive}` : "Source coverage"}</strong><span className="chip-caret">⌄</span></div>
        <div className="timezone-note">Business timezone <strong>Asia/Kolkata</strong></div>
      </div>

      {loading ? <LoadingPanel label="Loading source-aware metrics…" /> : error ? (
        <ErrorPanel message={error} retry={() => void load()} />
      ) : data?.coverage === "NO_DATA" ? (
        <div className="empty-dashboard">
          <div className="empty-illustration"><span>↗</span><span>◌</span><span>•</span></div>
          <span className="eyebrow">NO METRICS IN THIS PERIOD</span>
          <h2>There’s no commerce data to summarize yet.</h2>
          <p>Load a reviewed source or choose a period covered by your data. Historical records remain separate from simulations.</p>
          <div className="empty-meta"><span>MODE: {data?.data_mode}</span><span>SOURCE COVERAGE: NONE</span><span>TIME BASIS: {data?.period.basis}</span></div>
        </div>
      ) : (
        <div className="source-sections">
          {data?.sources.map((source) => <SourceMetrics key={`${source.source_id}-${source.currency}`} source={source} period={data.period} />)}
        </div>
      )}

      <div className="coverage-footer">
        <div><span className="coverage-dot" /><span>Data coverage</span><strong>{data?.coverage || "Checking"}</strong></div>
        <span>Metric rules are deterministic and source-aware.</span>
      </div>
    </>
  );
}

function SourceMetrics({
  source,
  period,
}: {
  source: DashboardOverview["sources"][number];
  period: DashboardOverview["period"];
}) {
  const currency = (value: string | null) => {
    if (value === null) return "—";
    const amount = Number(value);
    return Number.isFinite(amount)
      ? new Intl.NumberFormat("en-IN", { style: "currency", currency: source.currency }).format(amount)
      : `${source.currency} ${value}`;
  };
  const rate = source.cancellation_rate === null ? "—" : `${(Number(source.cancellation_rate) * 100).toFixed(2)}%`;
  const metrics = [
    { label: "Delivered item GMV", value: currency(source.delivered_item_gmv), helper: "Item price only · freight excluded", icon: "↗", color: "blue" },
    { label: "Total orders", value: source.total_orders.toLocaleString("en-IN"), helper: `${source.delivered_orders.toLocaleString("en-IN")} delivered`, icon: "▤", color: "teal" },
    { label: "Average order value", value: currency(source.average_order_value), helper: "Delivered orders only", icon: "◉", color: "violet" },
    { label: "Cancellation rate", value: rate, helper: `${source.cancelled_orders.toLocaleString("en-IN")} canceled orders`, icon: "⌁", color: "amber" },
  ];

  return (
    <section className="source-section">
      <div className="source-heading">
        <div><span className="eyebrow">SOURCE SUMMARY</span><h2>{source.source_id}</h2></div>
        <div className="source-badges"><span className="data-badge historical-badge">HISTORICAL</span><span className="data-badge currency-badge">{source.currency}</span></div>
      </div>
      <div className="metric-grid">
        {metrics.map((metric) => (
          <article className="metric-card" key={metric.label}>
            <div className="metric-top"><span>{metric.label}</span><span className={`metric-icon ${metric.color}`}>{metric.icon}</span></div>
            <strong className="metric-value">{metric.value}</strong>
            <span className="metric-helper">{metric.helper}</span>
          </article>
        ))}
      </div>
      <div className="provenance-panel">
        <div className="provenance-title"><span className="provenance-icon">⌑</span><div><strong>Source &amp; calculation context</strong><span>Use these labels when interpreting the summary.</span></div></div>
        <div className="provenance-details">
          <div><span>PERIOD</span><strong>{period.start_date} – {period.end_date_exclusive} <small>(end exclusive)</small></strong></div>
          <div><span>SOURCE TIMEZONE</span><strong>{source.source_timezone}</strong></div>
          <div><span>METRIC VERSION</span><strong>{source.metric_version}</strong></div>
          <div><span>BUSINESS TIMEZONE</span><strong>Asia/Kolkata</strong></div>
        </div>
        {source.source_timezone === "UNSPECIFIED" && <p className="provenance-note">Source timestamps are preserved as source-local values; no timezone conversion was applied.</p>}
      </div>
    </section>
  );
}

function AssistantPage({ user }: { user: CurrentUser }) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [dataMode, setDataMode] = useState<"HISTORICAL" | "SIMULATED" | "COMBINED">("HISTORICAL");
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
  const canUseSimulations = user.role === "ADMIN" || user.role === "OPS_MANAGER";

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
    setSaving(true);
    setError("");
    try {
      const saved = await apiRequest<ConversationMessage>(`/conversations/${selectedId}/messages`, {
        method: "POST",
        body: JSON.stringify({
          content: draft,
          data_mode: dataMode,
          simulation_run_id: dataMode === "HISTORICAL" ? null : simulationRunId,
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
              <div className="chat-header"><div><span className="eyebrow">PRIVATE CONVERSATION</span><h2>{conversations.find((item) => item.id === selectedId)?.title || "New conversation"}</h2></div><span className={`data-badge ${dataMode === "HISTORICAL" ? "historical-badge" : "simulated-badge"}`}>{dataMode}</span></div>
              <div className="message-list">
                {messages.length === 0 ? <div className="chat-prompt"><span>✳</span><strong>What would you like to understand?</strong><p>Try a question about sales performance, customer feedback or operational coverage.</p></div> : messages.map((message) => {
                  const rawInvestigationId = message.metadata.investigation_id;
                  const investigationId = typeof rawInvestigationId === "string" ? rawInvestigationId : null;
                  const result = investigationId ? investigationResults[investigationId] : undefined;
                  const status = result?.status || String(message.metadata.investigation_workflow || "");
                  const statusLabel = status === "QUEUED" ? "Investigation queued…"
                    : status === "RUNNING" ? "Investigating…"
                      : status === "COMPLETED" ? "Investigation complete"
                        : status === "FAILED" || status === "CANCELLED" ? `Investigation ${status.toLowerCase()}: ${result?.error || "see investigation status"}`
                          : status === "UNAVAILABLE" ? `Investigation status unavailable: ${result?.error || "try refreshing"}`
                            : status === "NOT_CONFIGURED" ? "Saved only · no investigation was started for this older message"
                              : "";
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
                        {result?.report && (
                          <div className="investigation-result">
                            <strong>Ops Brain investigation</strong>
                            <div className="report-context">
                              <span>{result.report.intent.replaceAll("_", " ")}</span>
                              <span>{result.report.data_mode}{result.report.simulation_run_id ? ` · run ${result.report.simulation_run_id}` : ""}</span>
                              <span>{result.report.period_start} to {result.report.period_end_exclusive} · {result.report.business_timezone}</span>
                              <span>Sources: {result.report.source_coverage.join(", ") || "none"}</span>
                            </div>
                            <p>{result.report.executive_summary}</p>
                            {result.report.findings.map((finding) => (
                              <div className="investigation-finding" key={finding.finding_id}>
                                <span>{finding.domain} · {finding.classification} · confidence {(finding.confidence * 100).toFixed(0)}%</span>
                                <p>{finding.statement}</p>
                                {finding.metrics.length > 0 && (
                                  <details className="report-metrics">
                                    <summary>Measured values ({finding.metrics.length})</summary>
                                    <div className="report-metric-list">
                                      {finding.metrics.map((metric, index) => (
                                        <div className="report-metric" key={`${metric.metric_name}-${metric.period_start}-${index}`}>
                                          <span>{metric.metric_name.replaceAll("_", " ")}</span>
                                          <strong>{metric.value}{metric.currency ? ` ${metric.currency}` : metric.unit ? ` ${metric.unit}` : ""}</strong>
                                          <small>{metric.period_start || ""}{metric.period_end_exclusive ? ` to ${metric.period_end_exclusive}` : ""}{Object.entries(metric.dimensions).map(([key, value]) => ` · ${key}: ${value}`).join("")}</small>
                                        </div>
                                      ))}
                                    </div>
                                  </details>
                                )}
                                {finding.evidence.length > 0 && (
                                  <details className="report-evidence">
                                    <summary>Evidence ({finding.evidence.length})</summary>
                                    {finding.evidence.map((item) => (
                                      <div className="evidence-item" key={item.evidence_id}>
                                        <strong>{item.record_type}</strong>
                                        <small>Evidence: {item.evidence_id}</small>
                                        <small>{item.source_dataset || "Source not specified"}{item.record_origin.length ? ` · ${item.record_origin.join(", ")}` : ""}{item.currency ? ` · ${item.currency}` : ""}{item.unit ? ` · ${item.unit}` : ""}</small>
                                        {(item.period_start || item.period_end_exclusive) && <small>Period: {item.period_start || "—"} to {item.period_end_exclusive || "—"}</small>}
                                        {item.metric_version && <small>Metric version: {item.metric_version}</small>}
                                        {item.aggregate_query && <small>{item.aggregate_query}</small>}
                                        {item.source_provenance.length > 0 && <small>Provenance: {item.source_provenance.map((source) => [source.dataset_version_id, source.ingestion_batch_id].filter(Boolean).join(" / ")).join("; ")}</small>}
                                        {item.limitations.length > 0 && <small>Limits: {item.limitations.join("; ")}</small>}
                                      </div>
                                    ))}
                                  </details>
                                )}
                                {finding.limitations.length > 0 && <small className="investigation-limitations">Limits: {finding.limitations.join("; ")}</small>}
                              </div>
                            ))}
                            {result.report.root_cause_assessment.candidate_causes.length > 0 && (
                              <section className="report-section"><h4>Cause assessment</h4>{result.report.root_cause_assessment.candidate_causes.map((candidate, index) => <p key={`${candidate.classification}-${index}`}><strong>{candidate.classification}:</strong> {candidate.cause} <small>{candidate.confidence_explanation}</small>{candidate.supporting_evidence_ids.length > 0 && <small>Supporting evidence: {candidate.supporting_evidence_ids.join(", ")}</small>}{candidate.contradictory_evidence_ids.length > 0 && <small>Contradictory evidence: {candidate.contradictory_evidence_ids.join(", ")}</small>}{candidate.limitations.length > 0 && <small>Limits: {candidate.limitations.join("; ")}</small>}</p>)}</section>
                            )}
                            {result.report.cross_domain_relationships.length > 0 && (
                              <section className="report-section"><h4>Cross-domain relationships</h4><ul>{result.report.cross_domain_relationships.map((relationship) => <li key={relationship}>{relationship}</li>)}</ul></section>
                            )}
                            {result.report.recommendations.length > 0 && (
                              <section className="report-section"><h4>Recommendations</h4>{result.report.recommendations.map((recommendation) => <article className="report-recommendation" key={recommendation.recommendation_id}><strong>{recommendation.guidance}</strong><p>{recommendation.rationale}</p><small>Expected impact: {recommendation.expected_impact}</small>{recommendation.risks.length > 0 && <small>Risks: {recommendation.risks.join("; ")}</small>}{recommendation.prerequisites.length > 0 && <small>Prerequisites: {recommendation.prerequisites.join("; ")}</small>}</article>)}</section>
                            )}
                            {result.report.proposed_action_references.length > 0 && <section className="report-section"><h4>Proposed action references</h4><ul>{result.report.proposed_action_references.map((reference) => <li key={reference}>{reference}</li>)}</ul></section>}
                            {result.report.missing_information.length > 0 && (
                              <small className="investigation-limitations">Still needed: {result.report.missing_information.join("; ")}</small>
                            )}
                            {(result.report.assumptions.length > 0 || result.report.limitations.length > 0) && <details className="report-evidence"><summary>Report assumptions and limits</summary>{result.report.assumptions.map((assumption) => <small key={assumption}>Assumption: {assumption}</small>)}{result.report.limitations.map((limitation) => <small key={limitation}>Limit: {limitation}</small>)}</details>}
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
                <textarea value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Ask a question about your operation…" rows={3} maxLength={10_000} />
                <div className="composer-controls">
                  <label className="field-label" htmlFor="assistant-data-mode">Data mode</label>
                  <select id="assistant-data-mode" className="form-select" value={dataMode} onChange={(event) => setDataMode(event.target.value as "HISTORICAL" | "SIMULATED" | "COMBINED")}>
                    <option value="HISTORICAL">Historical source data</option>
                    <option value="SIMULATED" disabled={!canUseSimulations}>Simulation only</option>
                    <option value="COMBINED" disabled={!canUseSimulations}>Historical + simulation</option>
                  </select>
                  {dataMode !== "HISTORICAL" && (
                    <>
                      <label className="field-label" htmlFor="assistant-simulation-run">Completed simulation run</label>
                      <select id="assistant-simulation-run" className="form-select" value={simulationRunId} onChange={(event) => setSimulationRunId(event.target.value)} disabled={simulationRuns.length === 0}>
                        <option value="">Select a run</option>
                        {simulationRuns.map((run) => <option value={run.id} key={run.id}>{run.scenario_version} · seed {run.seed} · {run.id}</option>)}
                      </select>
                      {simulationRunsError && <small className="inline-error">{simulationRunsError}</small>}
                      {simulationRuns.length === 0 && !simulationRunsError && <small>Create a completed run from Simulations before investigating simulated data.</small>}
                    </>
                  )}
                </div>
                <div className="composer-footer"><span><span className="composer-lock">⌑</span> Private history · {dataMode} investigation</span><button className="primary-button" disabled={saving || !draft.trim() || (dataMode !== "HISTORICAL" && !simulationRunId)}>{saving ? "Starting…" : "Investigate"}<span>↑</span></button></div>
              </form>
            </>
                )}
        </section>
      </div>
    </>
  );
}

function SimulationsPage() {
  const [scenarios, setScenarios] = useState<SimulationScenario[]>([]);
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [seed, setSeed] = useState(42);
  const [selectedScenario, setSelectedScenario] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const [scenarioResult, runResult] = await Promise.all([
        apiRequest<SimulationScenario[]>("/simulations/scenarios"),
        apiRequest<SimulationRun[]>("/simulations/runs"),
      ]);
      setScenarios(scenarioResult);
      setRuns(runResult);
      setSelectedScenario((current) => current || scenarioResult[0]?.id || "");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Simulation data could not be loaded.");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const createStarterScenario = async () => {
    setBusy(true);
    setError("");
    setNotice("");
    const stamp = new Date().toISOString().slice(0, 10).replaceAll("-", "");
    try {
      const scenario = await apiRequest<SimulationScenario>("/simulations/scenarios", {
        method: "POST",
        body: JSON.stringify({
          scenario_key: `starter-${stamp}-${Math.floor(Math.random() * 10_000)}`,
          name: "Stock pressure and campaign pause",
          description: "A deterministic demonstration scenario with inventory, marketing, and synthetic support signals.",
          scenario_version: "v1",
          configuration: {
            start_date: new Date().toISOString().slice(0, 10),
            duration_days: 7,
            currency: "BRL",
            products: [{ product_key: "demo-product-1", unit_price: "49.90", opening_stock: 24, reorder_level: 8, max_daily_demand: 9 }],
            campaigns: [{ campaign_key: "demo-campaign-1", channel: "email", daily_impressions: 1600, click_rate_bps: 850, conversion_rate_bps: 600, spend_per_day: "35.00", pause_on_day: 3 }],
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
      <div className="simulation-disclaimer"><span>✳</span><div><strong>Isolated by design</strong><p>Each run has its own seed, event lineage and scenario version. Simulated events never modify Olist history.</p></div></div>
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
                  <div className="run-info"><strong>{scenarios.find((item) => item.id === run.scenario_id)?.name || "Simulation scenario"}</strong><span>Seed {run.seed} <b>·</b> {run.scenario_version} <b>·</b> {run.generator_version}</span><small>{run.created_at ? new Date(run.created_at).toLocaleString() : "Recently completed"}</small></div>
                  <div className="run-event-count"><strong>{run.event_count}</strong><span>events</span></div>
                </article>
              ))}
            </div>
          )}
          <div className="run-domain-legend"><span><i className="legend-dot inventory-dot" />Inventory</span><span><i className="legend-dot campaign-dot" />Campaign</span><span><i className="legend-dot support-dot" />Support</span></div>
        </section>
      </div>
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
}

const actionTypes = [
  "RESTOCK_PRODUCT",
  "PAUSE_CAMPAIGN",
  "UPDATE_REORDER_LEVEL",
  "CREATE_SUPPORT_TICKET",
  "APPLY_SIMULATED_DISCOUNT",
];

function ActionsPage({ user }: { user: CurrentUser }) {
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [proposals, setProposals] = useState<ActionProposalView[]>([]);
  const [runId, setRunId] = useState("");
  const [actionType, setActionType] = useState(actionTypes[0]);
  const [payloadText, setPayloadText] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      const [runRows, proposalRows] = await Promise.all([
        apiRequest<SimulationRun[]>("/simulations/runs"),
        apiRequest<ActionProposalView[]>("/action-proposals"),
      ]);
      setRuns(runRows.filter((run) => run.status === "COMPLETED"));
      setRunId((current) => current || runRows.find((run) => run.status === "COMPLETED")?.id || "");
      setProposals(proposalRows);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Action proposals could not be loaded.");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const createProposal = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!runId) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const actionPayload = JSON.parse(payloadText) as Record<string, unknown>;
      if (actionPayload.simulation_run_id !== runId) {
        throw new Error("The JSON simulation_run_id must match the selected run.");
      }
      const proposal = await apiRequest<ActionProposalView>("/action-proposals", {
        method: "POST",
        body: JSON.stringify({ action_type: actionType, payload: actionPayload }),
      });
      const submitted = await apiRequest<ActionProposalView>(`/action-proposals/${proposal.id}/submit`, { method: "POST" });
      setNotice("Proposal submitted for approval. Execution will only write to this simulation run.");
      setPayloadText("");
      setProposals((items) => [submitted, ...items]);
    } catch (reason) {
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

  return (
    <>
      <PageHeading eyebrow="SIMULATED ACTIONS" title="Propose a controlled operation." description="Every action targets a completed simulation run, requires a separate approver, and is recorded in the audit trail." action={<span className="data-badge simulated-badge">SIMULATED ONLY</span>} />
      {error && <div className="inline-error page-error">{error}</div>}
      {notice && <div className="notice-bar page-notice"><span>✓</span>{notice}</div>}
      <div className="simulation-grid">
        <section className="surface-card action-form-card">
          <div className="section-title"><div><span className="eyebrow">NEW PROPOSAL</span><h2>Action details</h2></div></div>
          {runs.length === 0 ? <div className="runs-empty">Create a completed simulation run before proposing an action.</div> : (
            <form onSubmit={(event) => void createProposal(event)}>
              <label className="field-label" htmlFor="action-run">Completed simulation run</label>
              <select id="action-run" className="form-select" value={runId} onChange={(event) => setRunId(event.target.value)}>
                {runs.map((run) => <option key={run.id} value={run.id}>{run.scenario_version} · seed {run.seed} · {run.id}</option>)}
              </select>
              <label className="field-label" htmlFor="action-type">Allowlisted action type</label>
              <select id="action-type" className="form-select" value={actionType} onChange={(event) => setActionType(event.target.value)}>
                {actionTypes.map((type) => <option key={type}>{type}</option>)}
              </select>
              <label className="field-label" htmlFor="action-payload">Typed action payload (JSON)</label>
              <textarea id="action-payload" className="action-payload" value={payloadText} onChange={(event) => setPayloadText(event.target.value)} placeholder={`Include simulation_run_id: "${runId || "<selected run>"}", reason, and the fields required for ${actionType}.`} rows={11} required />
              <p className="scenario-description">The payload is versioned and hashed. Reviewers approve that exact version and hash; changing it requires a new approval.</p>
              <button className="primary-button run-button" disabled={busy || !runId || !payloadText.trim()}>{busy ? "Submitting…" : "Submit for approval"}<span>→</span></button>
            </form>
          )}
        </section>
        <section className="surface-card run-card">
          <div className="section-title"><div><span className="eyebrow">APPROVAL QUEUE</span><h2>Action proposals</h2></div><button className="icon-button" onClick={() => void load()} aria-label="Refresh proposals">↻</button></div>
          {proposals.length === 0 ? <div className="runs-empty">No proposals yet. Submitted actions appear here for review.</div> : (
            <div className="action-proposal-list">
              {proposals.map((item) => (
                <article className="action-proposal" key={item.id}>
                  <div className="action-proposal-heading"><strong>{item.action_type.replaceAll("_", " ")}</strong><span className={`data-badge ${item.status === "PENDING_APPROVAL" ? "historical-badge" : "simulated-badge"}`}>{item.status}</span></div>
                  <code>Run {item.simulation_run_id}</code>
                  <pre>{JSON.stringify(item.payload, null, 2)}</pre>
                  <small>Version {item.version} · SHA-256 {item.payload_hash.slice(0, 12)}…</small>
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
