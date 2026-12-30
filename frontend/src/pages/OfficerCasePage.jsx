import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  confirmLand,
  fetchApplication,
  fetchApplicationConfig,
  recordInspectionWithIdempotency
} from "../api/client";
import ProofAndSaplingPanel from "../components/ProofAndSaplingPanel";
import { enqueueUpload, generateIdempotencyId } from "../offline/queue";

export default function OfficerCasePage({ applicationId, onBack, onQueueChanged }) {
  const { t } = useTranslation();
  const [app, setApp] = useState(null);
  const [offlineSavedMsg, setOfflineSavedMsg] = useState("");
  const [landCategories, setLandCategories] = useState([
    "private_patta_placeholder",
    "hill_area_placeholder",
    "private_forest_placeholder",
    "plantation_placeholder",
    "government_poramboke_placeholder"
  ]);

  const [category, setCategory] = useState("");
  const [landReason, setLandReason] = useState("");

  const [advice, setAdvice] = useState("");
  const [inspectTrees, setInspectTrees] = useState([]);
  const [sendBackReason, setSendBackReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function loadCase() {
    const [data, cfg] = await Promise.all([
      fetchApplication(applicationId),
      fetchApplicationConfig().catch(() => null)
    ]);
    setApp(data);
    if (cfg?.land_categories?.length) {
      setLandCategories(cfg.land_categories);
    }
    setCategory(data.parcel?.category || data.parcel?.suggested_category || "");
    const initialTrees = (data.trees || []).map((tr, i) => ({
      id: tr.id,
      tag_no: tr.tag_no || `TAG-${data.id}-${i + 1}`,
      species: tr.species || "",
      girth_cm: tr.girth_cm ?? "",
      lat: tr.lat ?? data.parcel?.lat ?? "",
      lng: tr.lng ?? data.parcel?.lng ?? "",
      hasExistingPhoto: (tr.photos || []).some((p) => p.kind === "standing"),
      photoFile: null
    }));
    if (initialTrees.length === 0) {
      initialTrees.push({
        id: null,
        tag_no: `TAG-${data.id}-1`,
        species: data.tree_blocks?.[0]?.species || "",
        girth_cm: "",
        lat: data.parcel?.lat ?? "",
        lng: data.parcel?.lng ?? "",
        hasExistingPhoto: false,
        photoFile: null
      });
    }
    setInspectTrees(initialTrees);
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

  async function handleConfirmLand(actionType) {
    setError("");
    const suggested = app.parcel?.suggested_category || "";
    if (actionType === "confirm") {
      if (!category) {
        setError(t("officer.errors.categoryRequired"));
        return;
      }
      if (category !== suggested && !landReason.trim()) {
        setError(t("officer.errors.reasonForChange"));
        return;
      }
    } else if (!landReason.trim()) {
      setError(t("officer.errors.reasonForChange"));
      return;
    }

    setBusy(true);
    try {
      const updated = await confirmLand(app.id, {
        action: actionType,
        category,
        reason: landReason.trim()
      });
      setApp(updated);
      setLandReason("");
    } catch (err) {
      setError(err?.data?.detail || t("officer.errors.actionFailed"));
    } finally {
      setBusy(false);
    }
  }

  function fillTreeGps(index) {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition((pos) => {
      setInspectTrees((prev) =>
        prev.map((tr, i) =>
          i === index
            ? {
                ...tr,
                lat: Number(pos.coords.latitude.toFixed(6)),
                lng: Number(pos.coords.longitude.toFixed(6))
              }
            : tr
        )
      );
    });
  }

  async function handleSaveInspection(actionType, forceOffline = false) {
    setError("");
    setOfflineSavedMsg("");
    const form = new FormData();
    form.append("action", actionType);
    const fields = { action: actionType };
    const files = [];

    if (actionType === "send_back") {
      if (!sendBackReason.trim()) {
        setError(t("officer.errors.reasonForChange"));
        return;
      }
      form.append("reason", sendBackReason.trim());
      fields.reason = sendBackReason.trim();
    } else {
      for (const tr of inspectTrees) {
        if (!tr.tag_no.trim()) {
          setError(t("officer.errors.tagRequired"));
          return;
        }
        if (!tr.species.trim()) {
          setError(t("apply.errors.speciesRequired"));
          return;
        }
        if (!tr.girth_cm || Number(tr.girth_cm) <= 0) {
          setError(t("officer.errors.girthRequired"));
          return;
        }
        if (tr.lat === "" || tr.lng === "" || Number.isNaN(Number(tr.lat)) || Number.isNaN(Number(tr.lng))) {
          setError(t("officer.errors.gpsRequired"));
          return;
        }
        if (!tr.photoFile && !tr.hasExistingPhoto) {
          setError(t("officer.errors.photoRequired"));
          return;
        }
      }

      const treesJson = JSON.stringify(
        inspectTrees.map((tr) => ({
          id: tr.id,
          tag_no: tr.tag_no.trim(),
          species: tr.species.trim(),
          girth_cm: tr.girth_cm,
          lat: Number(tr.lat),
          lng: Number(tr.lng)
        }))
      );
      const visitedIso = new Date().toISOString();
      form.append("advice", advice.trim());
      form.append("visited_at", visitedIso);
      form.append("trees", treesJson);
      fields.advice = advice.trim();
      fields.visited_at = visitedIso;
      fields.trees = treesJson;

      inspectTrees.forEach((tr, idx) => {
        if (tr.photoFile) {
          form.append(`photo_${idx}`, tr.photoFile);
          files.push({ fieldName: `photo_${idx}`, file: tr.photoFile });
        }
      });
    }

    const url = `/api/applications/${app.id}/inspection/`;
    if (forceOffline || !navigator.onLine) {
      await enqueueUpload({ url, label: app.ref, fields, files });
      if (onQueueChanged) await onQueueChanged();
      setOfflineSavedMsg(t("offline.savedOffline"));
      return;
    }

    setBusy(true);
    try {
      const updated = await recordInspectionWithIdempotency(
        app.id,
        form,
        generateIdempotencyId()
      );
      setApp(updated);
    } catch (err) {
      if (!err.status) {
        await enqueueUpload({ url, label: app.ref, fields, files });
        if (onQueueChanged) await onQueueChanged();
        setOfflineSavedMsg(t("offline.savedOffline"));
      } else {
        setError(err?.data?.detail || t("officer.errors.actionFailed"));
      }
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
        <h2>{t("officer.heading")}</h2>
        <p>
          <strong>{t("timeline.reference")}:</strong> {app.ref}
        </p>
        <p>
          <strong>{t("apply.village")}:</strong> {app.parcel?.village} |{" "}
          <strong>{t("apply.surveyNo")}:</strong> {app.parcel?.survey_no}
        </p>
        <p>
          <strong>{t("apply.reason")}:</strong> {app.reason}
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

      {error && (
        <section className="card error-box" role="alert">
          <p className="error">{error}</p>
        </section>
      )}

      {app.status === "submitted" && (
        <section className="card stack">
          <h3>{t("officer.landHeading")}</h3>
          <div className="info-box">
            <strong>{t("officer.suggestedLabel")}:</strong>{" "}
            {t(`landCategories.${app.parcel?.suggested_category}`, app.parcel?.suggested_category)}
          </div>
          <label>
            <span>{t("officer.confirmedLabel")}</span>
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              {landCategories.map((cat) => (
                <option key={cat} value={cat}>
                  {t(`landCategories.${cat}`, cat)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>{t("officer.categoryReason")}</span>
            <textarea
              rows={2}
              value={landReason}
              onChange={(e) => setLandReason(e.target.value)}
            />
          </label>
          <div className="action-bar">
            <button
              type="button"
              className="btn-primary"
              disabled={busy}
              onClick={() => handleConfirmLand("confirm")}
            >
              {t("officer.confirmLandBtn")}
            </button>
            <button
              type="button"
              className="btn-danger-outline"
              disabled={busy}
              onClick={() => handleConfirmLand("send_back")}
            >
              {t("officer.sendBackBtn")}
            </button>
          </div>
        </section>
      )}

      {app.status === "land_confirmed" && (
        <section className="card stack">
          <h3>{t("officer.inspectionHeading")}</h3>
          <div className="info-box">
            <p>
              <strong>{t("officer.suggestedLabel")}:</strong>{" "}
              {t(`landCategories.${app.parcel?.suggested_category}`, app.parcel?.suggested_category)}
            </p>
            <p>
              <strong>{t("officer.confirmedLabel")}:</strong>{" "}
              {t(`landCategories.${app.parcel?.category}`, app.parcel?.category)}
            </p>
            {app.parcel?.category_reason && <p>{app.parcel.category_reason}</p>}
          </div>

          {inspectTrees.map((tr, idx) => (
            <div key={idx} className="subcard stack">
              <strong>{t("officer.treeTitle", { num: idx + 1 })}</strong>
              <label>
                <span>{t("officer.tagNo")} *</span>
                <input
                  type="text"
                  value={tr.tag_no}
                  placeholder={t("officer.tagPlaceholder")}
                  onChange={(e) =>
                    setInspectTrees((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, tag_no: e.target.value } : item))
                    )
                  }
                />
              </label>
              <label>
                <span>{t("apply.species")} *</span>
                <input
                  type="text"
                  value={tr.species}
                  onChange={(e) =>
                    setInspectTrees((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, species: e.target.value } : item))
                    )
                  }
                />
              </label>
              <label>
                <span>{t("officer.girthRequired")} *</span>
                <input
                  type="number"
                  step="0.1"
                  value={tr.girth_cm}
                  onChange={(e) =>
                    setInspectTrees((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, girth_cm: e.target.value } : item))
                    )
                  }
                />
              </label>
              <div className="row-between">
                <span>{t("apply.mapHeading")} *</span>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => fillTreeGps(idx)}
                >
                  {t("apply.useGps")}
                </button>
              </div>
              <div className="two-col">
                <label>
                  <span>{t("apply.latLabel")}</span>
                  <input
                    type="number"
                    step="0.000001"
                    value={tr.lat}
                    onChange={(e) =>
                      setInspectTrees((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, lat: e.target.value } : item))
                      )
                    }
                  />
                </label>
                <label>
                  <span>{t("apply.lngLabel")}</span>
                  <input
                    type="number"
                    step="0.000001"
                    value={tr.lng}
                    onChange={(e) =>
                      setInspectTrees((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, lng: e.target.value } : item))
                      )
                    }
                  />
                </label>
              </div>
              <label className="file-label">
                <span>{t("officer.standingPhoto")} *</span>
                <input
                  type="file"
                  accept="image/jpeg,image/png"
                  capture="environment"
                  onChange={(e) => {
                    const file = e.target.files?.[0] || null;
                    setInspectTrees((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, photoFile: file } : item))
                    );
                  }}
                />
              </label>
            </div>
          ))}

          <button
            type="button"
            className="btn-secondary"
            onClick={() =>
              setInspectTrees((prev) => [
                ...prev,
                {
                  id: null,
                  tag_no: `TAG-${app.id}-${prev.length + 1}`,
                  species: "",
                  girth_cm: "",
                  lat: app.parcel?.lat ?? "",
                  lng: app.parcel?.lng ?? "",
                  hasExistingPhoto: false,
                  photoFile: null
                }
              ])
            }
          >
            {t("officer.addTaggedTree")}
          </button>

          <label>
            <span>{t("officer.advice")}</span>
            <textarea rows={3} value={advice} onChange={(e) => setAdvice(e.target.value)} />
          </label>

          {offlineSavedMsg && <div className="warning-box">{offlineSavedMsg}</div>}

          <div className="action-bar">
            <button
              type="button"
              className="btn-primary"
              disabled={busy}
              onClick={() => handleSaveInspection("inspect", false)}
            >
              {t("officer.saveInspectionBtn")}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={busy}
              onClick={() => handleSaveInspection("inspect", true)}
            >
              {t("offline.saveOfflineBtn")}
            </button>
          </div>

          <div className="subcard stack">
            <label>
              <span>{t("officer.categoryReason")}</span>
              <textarea
                rows={2}
                value={sendBackReason}
                onChange={(e) => setSendBackReason(e.target.value)}
              />
            </label>
            <button
              type="button"
              className="btn-danger-outline"
              disabled={busy}
              onClick={() => handleSaveInspection("send_back")}
            >
              {t("officer.sendBackBtn")}
            </button>
          </div>
        </section>
      )}

      <ProofAndSaplingPanel app={app} userRole="officer" onUpdated={loadCase} />

      {app.permit && (
        <section className="card stack">
          <h3>{t("permit.heading")}</h3>
          <p>
            <strong>{t("permit.number")}:</strong> {app.permit.number}
          </p>
          <a href={app.permit.download_url} className="link-btn">
            {t("permit.downloadPdf")}
          </a>
        </section>
      )}
    </div>
  );
}
