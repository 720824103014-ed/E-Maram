import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  cancelPermit,
  fetchApplication,
  fetchApplicationConfig,
  submitDecision
} from "../api/client";
import ProofAndSaplingPanel from "../components/ProofAndSaplingPanel";

function formatIst(isoString) {
  if (!isoString) return "";
  return new Date(isoString).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short"
  });
}

export default function CommitteeReviewPage({ applicationId, onBack, onOpenVerify }) {
  const { t } = useTranslation();
  const [app, setApp] = useState(null);
  const [result, setResult] = useState("approved");
  const [reason, setReason] = useState("");
  const [replacementCount, setReplacementCount] = useState(10);
  const [conditionNotes, setConditionNotes] = useState("");
  const [cancelReason, setCancelReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function loadCase() {
    return Promise.all([
      fetchApplication(applicationId),
      fetchApplicationConfig().catch(() => null)
    ]).then(([data, cfg]) => {
      setApp(data);
      const ratio = cfg?.replanting_ratio ?? 10;
      const total = Math.max(1, data.total_trees_count || 1);
      setReplacementCount(total * ratio);
    });
  }

  useEffect(() => {
    loadCase();
  }, [applicationId]);

  if (!app) {
    return (
      <section className="card">
        <p>{t("health.checking")}</p>
      </section>
    );
  }

  async function handleDecide(e) {
    e.preventDefault();
    setError("");
    if (!reason.trim()) {
      setError(t("committee.errors.reasonRequired"));
      return;
    }
    setBusy(true);
    try {
      const updated = await submitDecision(app.id, {
        result,
        reason: reason.trim(),
        conditions:
          result === "approved"
            ? {
                replacement_count: Number(replacementCount) || 0,
                notes: conditionNotes.trim()
              }
            : {}
      });
      setApp(updated);
      setReason("");
    } catch (err) {
      setError(err?.data?.detail || t("committee.errors.failed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelPermit() {
    setError("");
    if (!cancelReason.trim()) {
      setError(t("committee.errors.cancelReasonRequired"));
      return;
    }
    setBusy(true);
    try {
      const updated = await cancelPermit(app.id, cancelReason.trim());
      setApp(updated);
      setCancelReason("");
    } catch (err) {
      setError(err?.data?.detail || t("committee.errors.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div className="row-between">
        <button type="button" className="btn-secondary" onClick={onBack}>
          {t("app.backToList")}
        </button>
        <span className="status-pill ok">{t(`statuses.${app.status}`, app.status)}</span>
      </div>

      <section className="card stack">
        <h2>{t("committee.heading")}</h2>
        <p>
          <strong>{t("timeline.reference")}:</strong> {app.ref}
        </p>
        <p>
          <strong>{t("committee.applicantLabel")}:</strong> {app.applicant_name}
        </p>
        <p>
          <strong>{t("apply.village")}:</strong> {app.parcel?.village} |{" "}
          <strong>{t("apply.surveyNo")}:</strong> {app.parcel?.survey_no}
        </p>
        <p>
          <strong>{t("apply.reason")}:</strong> {app.reason}
        </p>

        <div className="subcard stack">
          <strong>{t("committee.landSummary")}</strong>
          <p>
            {t("officer.suggestedLabel")}:{" "}
            {t(`landCategories.${app.parcel?.suggested_category}`, app.parcel?.suggested_category)}
          </p>
          <p>
            {t("officer.confirmedLabel")}:{" "}
            {t(`landCategories.${app.parcel?.category}`, app.parcel?.category)}
          </p>
          {app.parcel?.category_reason && <p>{app.parcel.category_reason}</p>}
        </div>

        {(app.documents || []).length > 0 && (
          <div className="subcard stack">
            <strong>{t("apply.steps.documents")}</strong>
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
          </div>
        )}

        {(app.inspections || []).length > 0 && (
          <div className="subcard stack">
            <strong>{t("committee.inspectionSummary")}</strong>
            {app.inspections.map((insp) => (
              <div key={insp.id}>
                <p>
                  {insp.officer_name} ({formatIst(insp.visited_at_ist)})
                </p>
                {insp.advice && <p>{insp.advice}</p>}
              </div>
            ))}
          </div>
        )}

        <div className="subcard stack">
          <strong>{t("committee.taggedTrees")}</strong>
          {(app.trees || []).map((tr) => (
            <div key={tr.id} className="case-item stack">
              <p>
                <strong>{tr.tag_no || "-"}</strong> — {tr.species} ({tr.girth_cm || "-"} cm)
              </p>
              <p className="muted">
                GPS: {tr.lat ?? "-"}, {tr.lng ?? "-"}
              </p>
              {(tr.photos || []).map((photo) => (
                <img
                  key={photo.id}
                  src={photo.download_url}
                  alt={tr.tag_no || tr.species}
                  className="evidence-photo"
                />
              ))}
            </div>
          ))}
        </div>
      </section>

      {error && (
        <section className="card error-box" role="alert">
          <p className="error">{error}</p>
        </section>
      )}

      {app.status === "inspected" && (
        <section className="card stack">
          <h3>{t("committee.decisionHeading")}</h3>
          <form onSubmit={handleDecide} className="stack">
            <label>
              <span>{t("committee.decisionResult")}</span>
              <select value={result} onChange={(e) => setResult(e.target.value)}>
                <option value="approved">{t("committee.approve")}</option>
                <option value="rejected">{t("committee.reject")}</option>
                <option value="sent_back">{t("committee.sendBack")}</option>
              </select>
            </label>

            {result === "approved" && (
              <>
                <label>
                  <span>{t("committee.replacementCount")}</span>
                  <input
                    type="number"
                    min="0"
                    value={replacementCount}
                    onChange={(e) => setReplacementCount(e.target.value)}
                  />
                </label>
                <label>
                  <span>{t("committee.conditionNotes")}</span>
                  <input
                    type="text"
                    value={conditionNotes}
                    onChange={(e) => setConditionNotes(e.target.value)}
                  />
                </label>
              </>
            )}

            <label>
              <span>{t("committee.decisionReason")} *</span>
              <textarea
                rows={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                required
              />
            </label>

            <button type="submit" className="btn-primary" disabled={busy}>
              {t("committee.submitDecision")}
            </button>
          </form>
        </section>
      )}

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
            <button
              type="button"
              className="btn-secondary"
              onClick={() => onOpenVerify(app.permit.token)}
            >
              {t("permit.verifyLink")}
            </button>
          </div>
          {app.permit.status === "valid" && (
            <div className="subcard stack">
              <label>
                <span>{t("committee.cancelReason")}</span>
                <input
                  type="text"
                  value={cancelReason}
                  onChange={(e) => setCancelReason(e.target.value)}
                />
              </label>
              <button
                type="button"
                className="btn-danger-outline"
                disabled={busy}
                onClick={handleCancelPermit}
              >
                {t("committee.cancelPermit")}
              </button>
            </div>
          )}
        </section>
      )}

      <ProofAndSaplingPanel app={app} userRole="committee" onUpdated={loadCase} />

      {(app.decisions || []).length > 0 && (
        <section className="card stack">
          <h3>{t("committee.pastDecisions")}</h3>
          {app.decisions.map((d) => (
            <div key={d.id} className="case-item">
              <div className="row-between">
                <strong>{t(`statuses.${d.result}`, d.result)}</strong>
                <span className="muted">{formatIst(d.at_ist)}</span>
              </div>
              <p>{d.reason}</p>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
