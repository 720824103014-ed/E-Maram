import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchApplication } from "../api/client";
import ProofAndSaplingPanel from "../components/ProofAndSaplingPanel";

const PROGRESS_STEPS = [
  "submitted",
  "land_confirmed",
  "inspected",
  "approved",
  "proof_received",
  "replanting",
  "closed"
];

function formatIst(isoString) {
  if (!isoString) return "";
  return new Date(isoString).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short"
  });
}

export default function ApplicationStatusPage({
  applicationId,
  userRole,
  onEdit,
  onBack,
  onOpenVerify
}) {
  const { t } = useTranslation();
  const [app, setApp] = useState(null);
  const [loading, setLoading] = useState(true);

  function reloadApp() {
    return fetchApplication(applicationId).then((data) => setApp(data));
  }

  useEffect(() => {
    setLoading(true);
    reloadApp().finally(() => setLoading(false));
  }, [applicationId]);

  if (loading) {
    return (
      <section className="card">
        <p>{t("health.checking")}</p>
      </section>
    );
  }

  if (!app) {
    return (
      <section className="card">
        <button type="button" className="btn-secondary" onClick={onBack}>
          {t("app.backToList")}
        </button>
      </section>
    );
  }

  const completedDates = {};
  for (const log of app.timeline || []) {
    const afterStatus = log.after?.status;
    if (afterStatus && !completedDates[afterStatus]) {
      completedDates[afterStatus] = log.at_ist || log.at;
    }
  }

  const latestSentBack = [...(app.timeline || [])]
    .reverse()
    .find((entry) => entry.after?.status === "sent_back");

  const currentIdx = PROGRESS_STEPS.indexOf(app.status);

  return (
    <div className="stack">
      <div className="row-between">
        <button type="button" className="btn-secondary" onClick={onBack}>
          {t("app.backToList")}
        </button>
        {userRole === "applicant" &&
          (app.status === "draft" || app.status === "sent_back") && (
            <button type="button" className="btn-primary" onClick={() => onEdit(app.id)}>
              {app.status === "sent_back" ? t("cases.editResubmit") : t("cases.continueDraft")}
            </button>
          )}
      </div>

      <section className="card stack">
        <div className="row-between">
          <h2>{t("timeline.heading")}</h2>
          {app.is_sample && <span className="badge">{t("cases.sampleTag")}</span>}
        </div>
        <p>
          <strong>{t("timeline.reference")}:</strong> {app.ref}
        </p>
        <p>
          <strong>{t("cases.statusLabel")}:</strong>{" "}
          <span className="status-pill ok">{t(`statuses.${app.status}`, app.status)}</span>
        </p>
        {app.submitted_at_ist && (
          <p>
            <strong>{t("timeline.submittedAt")}:</strong> {formatIst(app.submitted_at_ist)}
          </p>
        )}
      </section>

      {app.status === "sent_back" && latestSentBack && (
        <section className="card error-box">
          <strong>{t("timeline.sentBackNotice")}</strong>
          <p>{latestSentBack.reason}</p>
        </section>
      )}

      <section className="card info-box">
        <strong>{t("timeline.nextStepHeading")}</strong>
        <p>{t(`timeline.nextStep.${app.status}`, app.status)}</p>
      </section>

      {app.permit && (
        <section className="card stack">
          <h3>{t("permit.heading")}</h3>
          <p>
            <strong>{t("permit.number")}:</strong> {app.permit.number}
          </p>
          <p>
            <strong>{t("permit.status")}:</strong>{" "}
            {t(`permit.states.${app.permit.status}`, app.permit.status)}
          </p>
          <p>
            <strong>{t("permit.validUntil")}:</strong> {formatIst(app.permit.valid_until_ist)}
          </p>
          <div className="action-bar">
            <a href={app.permit.download_url} className="link-btn">
              {t("permit.downloadPdf")}
            </a>
            {onOpenVerify && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => onOpenVerify(app.permit.token)}
              >
                {t("permit.verifyLink")}
              </button>
            )}
          </div>
        </section>
      )}

      <ProofAndSaplingPanel app={app} userRole={userRole} onUpdated={reloadApp} />

      <section className="card stack">
        <h3>{t("timeline.stepsHeading")}</h3>
        <ul className="case-list">
          {PROGRESS_STEPS.map((stepKey, idx) => {
            const done = Boolean(completedDates[stepKey]) || (currentIdx >= idx && currentIdx !== -1);
            const stateText = done
              ? t("timeline.stepDone")
              : idx === currentIdx + 1 || (app.status === "draft" && idx === 0)
              ? t("timeline.stepWaiting")
              : t("timeline.stepPending");
            return (
              <li key={stepKey} className="case-item row-between">
                <div>
                  <strong>{t(`statuses.${stepKey}`, stepKey)}</strong>
                  {completedDates[stepKey] && (
                    <p className="muted">{formatIst(completedDates[stepKey])}</p>
                  )}
                </div>
                <span className={`badge ${done ? "badge-ok" : ""}`}>{stateText}</span>
              </li>
            );
          })}
        </ul>
      </section>

      <section className="card stack">
        <h3>{t("timeline.detailsHeading")}</h3>
        <p>
          <strong>{t("apply.village")}:</strong> {app.parcel?.village || "-"}
        </p>
        <p>
          <strong>{t("apply.surveyNo")}:</strong> {app.parcel?.survey_no || "-"}
        </p>
        <p>
          <strong>{t("apply.reason")}:</strong> {app.reason || "-"}
        </p>
        <p>
          <strong>{t("apply.totalTrees", { count: app.total_trees_count ?? 0 })}</strong>
        </p>
        {(app.documents || []).length > 0 && (
          <ul className="plain-list">
            {app.documents.map((doc) => (
              <li key={doc.id} className="row-between doc-row">
                <span>
                  {t(`docTypes.${doc.type}`, doc.type)}: {doc.filename}
                </span>
                <a href={doc.download_url} className="link-btn">
                  {t("timeline.download")}
                </a>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card stack">
        <h3>{t("timeline.historyHeading")}</h3>
        <ul className="case-list">
          {(app.timeline || []).map((entry) => (
            <li key={entry.id} className="case-item">
              <div className="row-between">
                <strong>
                  {entry.after?.status
                    ? t(`statuses.${entry.after.status}`, entry.after.status)
                    : entry.action}
                </strong>
                <span className="muted">{formatIst(entry.at_ist)}</span>
              </div>
              {entry.reason && <p>{entry.reason}</p>}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
