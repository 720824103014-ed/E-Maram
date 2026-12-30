import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchApplications, fetchHealth, fetchMe, login, logout } from "../api/client";
import ApplicationFormPage from "./ApplicationFormPage";
import ApplicationStatusPage from "./ApplicationStatusPage";
import AdminPage from "./AdminPage";
import CommitteeReviewPage from "./CommitteeReviewPage";
import DashboardPage from "./DashboardPage";
import OfficerCasePage from "./OfficerCasePage";
import { countPendingUploads, syncPendingUploads } from "../offline/queue";

export default function HomePage({ onOpenVerify, onOpenReport }) {
  const { t, i18n } = useTranslation();
  const [health, setHealth] = useState({ state: "checking", data: null });
  const [user, setUser] = useState(null);
  const [cases, setCases] = useState([]);
  const [mobile, setMobile] = useState("");
  const [password, setPassword] = useState("");
  const [verifyTokenInput, setVerifyTokenInput] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [view, setView] = useState({ mode: "list", appId: null });
  const [waitingCount, setWaitingCount] = useState(0);
  const [syncing, setSyncing] = useState(false);

  async function refreshPendingCount() {
    const count = await countPendingUploads().catch(() => 0);
    setWaitingCount(count);
  }

  async function handleSyncQueue() {
    setSyncing(true);
    try {
      await syncPendingUploads();
      await refreshPendingCount();
      if (user) await refreshCases();
    } finally {
      setSyncing(false);
    }
  }

  async function refreshCases() {
    const listData = await fetchApplications();
    setCases(listData.results || []);
  }

  async function loadSessionAndCases() {
    try {
      const meData = await fetchMe();
      setUser(meData.user);
      await refreshCases();
    } catch {
      setUser(null);
      setCases([]);
    }
  }

  useEffect(() => {
    fetchHealth()
      .then((data) => setHealth({ state: "ok", data }))
      .catch(() => setHealth({ state: "error", data: null }));
    loadSessionAndCases();
    refreshPendingCount();

    const onOnline = () => {
      handleSyncQueue();
    };
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  }, []);

  async function handleLogin(e) {
    e.preventDefault();
    setErrorMsg("");
    try {
      const res = await login(mobile, password);
      setUser(res.user);
      setPassword("");
      await refreshCases();
    } catch {
      setErrorMsg(t("auth.loginFailed"));
    }
  }

  async function handleLogout() {
    await logout();
    setUser(null);
    setCases([]);
    setView({ mode: "list", appId: null });
  }

  function toggleLanguage() {
    i18n.changeLanguage(i18n.language === "en" ? "ta" : "en");
  }

  return (
    <main className="page">
      <header className="topbar">
        <div className="min-w-0">
          <h1>{t("app.title")}</h1>
          <p className="subtitle">{t("app.subtitle")}</p>
        </div>
        <button type="button" className="btn-secondary" onClick={toggleLanguage}>
          {t("app.languageToggle")}
        </button>
      </header>

      {!user ? (
        <>
          <section className="card">
            <h2>{t("health.heading")}</h2>
            <p className={`status-pill ${health.state}`}>
              {health.state === "checking" && t("health.checking")}
              {health.state === "ok" && t("health.ok")}
              {health.state === "error" && t("health.error")}
            </p>
          </section>

          <section className="card">
            <h2>{t("auth.heading")}</h2>
            <form onSubmit={handleLogin} className="stack">
              <label>
                <span>{t("auth.mobileLabel")}</span>
                <input
                  type="tel"
                  value={mobile}
                  onChange={(e) => setMobile(e.target.value)}
                  required
                />
              </label>
              <label>
                <span>{t("auth.passwordLabel")}</span>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </label>
              {errorMsg && <p className="error">{errorMsg}</p>}
              <button type="submit" className="btn-primary">
                {t("auth.signIn")}
              </button>
            </form>
          </section>

          <section className="card stack">
            <h2>{t("permit.verifyHeading")}</h2>
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                if (verifyTokenInput.trim()) onOpenVerify(verifyTokenInput.trim());
              }}
            >
              <label>
                <span>{t("permit.tokenInputLabel")}</span>
                <input
                  type="text"
                  value={verifyTokenInput}
                  onChange={(e) => setVerifyTokenInput(e.target.value)}
                />
              </label>
              <button type="submit" className="btn-secondary">
                {t("permit.checkBtn")}
              </button>
            </form>
          </section>

          <section className="card stack">
            <h2>{t("report.heading")}</h2>
            <p className="muted">{t("report.privacyNote")}</p>
            <button type="button" className="btn-secondary" onClick={onOpenReport}>
              {t("report.openBtn")}
            </button>
          </section>
        </>
      ) : (
        <>
          {waitingCount > 0 && (
            <section className="card warning-box row-between">
              <strong>{t("offline.waitingBanner", { count: waitingCount })}</strong>
              <button
                type="button"
                className="btn-secondary"
                disabled={syncing}
                onClick={handleSyncQueue}
              >
                {syncing ? t("offline.syncing") : t("offline.syncNow")}
              </button>
            </section>
          )}
          <section className="card row-between">
            <div>
              <p>
                <strong>{t("auth.signedInAs")}:</strong> {user.name} ({user.mobile})
              </p>
              <p>
                <strong>{t("auth.roleLabel")}:</strong> {t(`roles.${user.role}`)}
              </p>
            </div>
            <button type="button" className="btn-secondary" onClick={handleLogout}>
              {t("auth.signOut")}
            </button>
          </section>

          {view.mode === "form" && (
            <ApplicationFormPage
              applicationId={view.appId}
              onBack={async () => {
                await refreshCases();
                setView({ mode: "list", appId: null });
              }}
              onSavedOrSubmitted={async (submittedId) => {
                await refreshCases();
                setView({ mode: "status", appId: submittedId });
              }}
            />
          )}

          {view.mode === "status" && (
            <ApplicationStatusPage
              applicationId={view.appId}
              userRole={user.role}
              onEdit={(id) => setView({ mode: "form", appId: id })}
              onOpenVerify={onOpenVerify}
              onBack={async () => {
                await refreshCases();
                setView({ mode: "list", appId: null });
              }}
            />
          )}

          {view.mode === "officer" && (
            <OfficerCasePage
              applicationId={view.appId}
              onQueueChanged={refreshPendingCount}
              onBack={async () => {
                await refreshPendingCount();
                await refreshCases();
                setView({ mode: "list", appId: null });
              }}
            />
          )}

          {view.mode === "dashboard" && (
            <DashboardPage
              onOpenCase={(id) => setView({ mode: "status", appId: id })}
              onBack={async () => {
                await refreshCases();
                setView({ mode: "list", appId: null });
              }}
            />
          )}

          {view.mode === "admin" && (
            <AdminPage
              onBack={async () => {
                await refreshCases();
                setView({ mode: "list", appId: null });
              }}
            />
          )}

          {view.mode === "committee" && (
            <CommitteeReviewPage
              applicationId={view.appId}
              onOpenVerify={onOpenVerify}
              onBack={async () => {
                await refreshCases();
                setView({ mode: "list", appId: null });
              }}
            />
          )}

          {view.mode === "list" && (
            <section className="card stack">
              <div className="row-between">
                <h2>
                  {user.role === "officer" || user.role === "committee"
                    ? t("cases.assignedHeading")
                    : t("cases.heading")}
                </h2>
                <div className="action-bar">
                  {user.role === "admin" && (
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={() => setView({ mode: "admin", appId: null })}
                    >
                      {t("admin.openBtn")}
                    </button>
                  )}
                  {["officer", "committee", "admin"].includes(user.role) && (
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => setView({ mode: "dashboard", appId: null })}
                    >
                      {t("dashboard.openBtn")}
                    </button>
                  )}
                  {user.role === "applicant" && (
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={() => setView({ mode: "form", appId: null })}
                    >
                      {t("cases.newApplication")}
                    </button>
                  )}
                </div>
              </div>

              {cases.length === 0 ? (
                <p>{t("cases.empty")}</p>
              ) : (
                <ul className="case-list">
                  {cases.map((item) => (
                    <li key={item.id} className="case-item stack">
                      <div className="row-between">
                        <strong>{item.ref}</strong>
                        {item.is_sample && <span className="badge">{t("cases.sampleTag")}</span>}
                      </div>
                      <p>
                        {t("cases.statusLabel")}:{" "}
                        <strong>{t(`statuses.${item.status}`, item.status)}</strong>
                      </p>
                      {item.parcel && (
                        <p>
                          {t("cases.villageLabel")}: {item.parcel.village || "-"} |{" "}
                          {t("cases.surveyLabel")}: {item.parcel.survey_no || "-"}
                        </p>
                      )}
                      {item.total_trees_count !== undefined && (
                        <p>
                          {t("cases.treeCountLabel")}: {item.total_trees_count}
                        </p>
                      )}
                      <div className="action-bar">
                        {user.role === "applicant" &&
                        (item.status === "draft" || item.status === "sent_back") ? (
                          <button
                            type="button"
                            className="btn-primary"
                            onClick={() => setView({ mode: "form", appId: item.id })}
                          >
                            {item.status === "sent_back"
                              ? t("cases.editResubmit")
                              : t("cases.continueDraft")}
                          </button>
                        ) : null}

                        {user.role === "officer" && (
                          <button
                            type="button"
                            className="btn-primary"
                            onClick={() => setView({ mode: "officer", appId: item.id })}
                          >
                            {t("cases.openOfficer")}
                          </button>
                        )}

                        {user.role === "committee" && (
                          <button
                            type="button"
                            className="btn-primary"
                            onClick={() => setView({ mode: "committee", appId: item.id })}
                          >
                            {t("cases.openCommittee")}
                          </button>
                        )}

                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => setView({ mode: "status", appId: item.id })}
                        >
                          {t("cases.viewStatus")}
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </>
      )}
    </main>
  );
}
