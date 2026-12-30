import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  fetchDashboard,
  fetchStaffReports,
  handleStaffReport
} from "../api/client";

export default function DashboardPage({ onBack, onOpenCase }) {
  const { t } = useTranslation();
  const [data, setData] = useState(null);
  const [reports, setReports] = useState([]);
  const [activeDrill, setActiveDrill] = useState("pending");
  const [reportNotes, setReportNotes] = useState({});
  const [error, setError] = useState("");

  async function loadAll() {
    try {
      const [dashData, repData] = await Promise.all([
        fetchDashboard(true),
        fetchStaffReports()
      ]);
      setData(dashData);
      setReports(repData.results || []);
    } catch {
      setError(t("dashboard.loadFailed"));
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function moderateReport(reportId, statusValue) {
    setError("");
    const notes = (reportNotes[reportId] || "").trim();
    if (!notes) {
      setError(t("dashboard.errors.reportNoteRequired"));
      return;
    }
    try {
      await handleStaffReport(reportId, statusValue, notes);
      await loadAll();
    } catch (err) {
      setError(err?.data?.detail || t("dashboard.loadFailed"));
    }
  }

  if (!data) {
    return (
      <section className="card">
        <p>{error || t("health.checking")}</p>
      </section>
    );
  }

  const maxMonthCount = Math.max(
    1,
    ...(data.cases_by_month || []).map((m) => m.count)
  );

  return (
    <div className="stack">
      <div className="row-between">
        <button type="button" className="btn-secondary" onClick={onBack}>
          {t("app.backToList")}
        </button>
        <a href="/api/dashboard/export/" className="link-btn">
          {t("dashboard.exportCsv")}
        </a>
      </div>

      {data.sample_cases_count > 0 && (
        <div className="warning-box">
          {t("dashboard.sampleNotice", {
            sample: data.sample_cases_count,
            real: data.real_cases_count
          })}
        </div>
      )}

      {error && (
        <div className="card error-box" role="alert">
          <p className="error">{error}</p>
        </div>
      )}

      <section className="dash-grid">
        <button
          type="button"
          className={`dash-card ${activeDrill === "pending" ? "active" : ""}`}
          onClick={() => setActiveDrill("pending")}
        >
          <span className="muted">{t("dashboard.pendingCases")}</span>
          <strong className="dash-num">{data.pending_cases}</strong>
        </button>

        <div className="dash-card">
          <span className="muted">{t("dashboard.medianDays")}</span>
          <strong className="dash-num">
            {data.median_decision_days !== null ? data.median_decision_days : "-"}
          </strong>
        </div>

        <button
          type="button"
          className={`dash-card ${activeDrill === "flags" ? "active" : ""}`}
          onClick={() => setActiveDrill("flags")}
        >
          <span className="muted">{t("dashboard.openFlags")}</span>
          <strong className="dash-num">{data.open_flags}</strong>
        </button>

        <button
          type="button"
          className={`dash-card ${activeDrill === "checks" ? "active" : ""}`}
          onClick={() => setActiveDrill("checks")}
        >
          <span className="muted">{t("dashboard.checksDue")}</span>
          <strong className="dash-num">{data.sapling_checks_due}</strong>
        </button>

        <div className="dash-card">
          <span className="muted">{t("dashboard.saplingSurvival")}</span>
          <strong className="dash-num">
            {data.sapling_survival.checked > 0
              ? `${data.sapling_survival.alive}/${data.sapling_survival.checked} (${data.sapling_survival.percentage}%)`
              : "-"}
          </strong>
        </div>

        <button
          type="button"
          className={`dash-card ${activeDrill === "reports" ? "active" : ""}`}
          onClick={() => setActiveDrill("reports")}
        >
          <span className="muted">{t("dashboard.pendingReports")}</span>
          <strong className="dash-num">{data.pending_reports}</strong>
        </button>
      </section>

      {activeDrill === "pending" && (
        <section className="card stack">
          <h3>{t("dashboard.pendingCases")}</h3>
          {(data.pending_cases_list || []).length === 0 ? (
            <p className="muted">{t("cases.empty")}</p>
          ) : (
            <ul className="case-list">
              {data.pending_cases_list.map((c) => (
                <li key={c.id} className="case-item row-between">
                  <div>
                    <strong>{c.ref}</strong> ({t(`statuses.${c.status}`, c.status)})
                    <p className="muted">{c.village}</p>
                  </div>
                  {onOpenCase && (
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => onOpenCase(c.id)}
                    >
                      {t("cases.viewStatus")}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {activeDrill === "flags" && (
        <section className="card stack">
          <h3>{t("dashboard.openFlags")}</h3>
          {(data.open_flags_list || []).length === 0 ? (
            <p className="muted">{t("proof.noFlags")}</p>
          ) : (
            <ul className="case-list">
              {data.open_flags_list.map((f) => (
                <li key={f.id} className="case-item">
                  <strong>
                    {f.application_ref} ({f.tree_tag || "-"})
                  </strong>
                  <p>{t(`proof.flagTypes.${f.type}`, f.type)}: {f.reason}</p>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {activeDrill === "checks" && (
        <section className="card stack">
          <h3>{t("dashboard.checksDue")}</h3>
          {(data.checks_due_list || []).length === 0 ? (
            <p className="muted">{t("dashboard.noneDue")}</p>
          ) : (
            <ul className="case-list">
              {data.checks_due_list.map((c) => (
                <li key={c.id} className="case-item">
                  <strong>
                    {c.application_ref} — {c.month_interval}m
                  </strong>
                  <p className="muted">
                    {t("proof.dueOn")}: {c.due_on}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {activeDrill === "reports" && (
        <section className="card stack">
          <h3>{t("dashboard.publicReportsReview")}</h3>
          {reports.length === 0 ? (
            <p className="muted">{t("dashboard.noReports")}</p>
          ) : (
            <ul className="case-list">
              {reports.map((r) => (
                <li key={r.id} className="case-item stack">
                  <div className="row-between">
                    <strong>{r.ref}</strong>
                    <span className="badge">{r.status}</span>
                  </div>
                  <p>{r.details}</p>
                  <p className="muted">
                    {r.lat}, {r.lng}
                  </p>
                  {r.photo_url && (
                    <img src={r.photo_url} alt={r.ref} className="evidence-photo" />
                  )}
                  {r.status === "pending_review" && (
                    <div className="stack">
                      <input
                        type="text"
                        placeholder={t("dashboard.actionNotesPlaceholder")}
                        value={reportNotes[r.id] || ""}
                        onChange={(e) =>
                          setReportNotes((prev) => ({ ...prev, [r.id]: e.target.value }))
                        }
                      />
                      <div className="action-bar">
                        <button
                          type="button"
                          className="btn-primary"
                          onClick={() => moderateReport(r.id, "verified")}
                        >
                          {t("dashboard.verifyReport")}
                        </button>
                        <button
                          type="button"
                          className="btn-danger-outline"
                          onClick={() => moderateReport(r.id, "dismissed")}
                        >
                          {t("dashboard.dismissReport")}
                        </button>
                      </div>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section className="card stack">
        <h3>{t("dashboard.casesByMonth")}</h3>
        {(data.cases_by_month || []).map((row) => (
          <div key={row.month} className="stack" style={{ gap: 4 }}>
            <div className="row-between">
              <span>{row.month}</span>
              <strong>{row.count}</strong>
            </div>
            <div className="bar-track">
              <div
                className="bar-fill"
                style={{ width: `${Math.round((row.count / maxMonthCount) * 100)}%` }}
              />
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}
