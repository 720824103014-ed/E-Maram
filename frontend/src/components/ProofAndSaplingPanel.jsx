import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  closeApplication,
  recordSapling,
  recordSaplingCheck,
  reviewFlag,
  startReplanting,
  uploadTreePhoto
} from "../api/client";

function currentLocalDateTimeInput() {
  const now = new Date();
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
  return now.toISOString().slice(0, 16);
}

function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

export default function ProofAndSaplingPanel({ app, userRole, onUpdated }) {
  const { t } = useTranslation();
  const [stumpForms, setStumpForms] = useState({});
  const [saplingForms, setSaplingForms] = useState({});
  const [checkPhotos, setCheckPhotos] = useState({});
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  const canShow = ["approved", "proof_received", "replanting", "closed"].includes(app.status);
  if (!canShow) return null;

  const canUploadProof =
    (userRole === "applicant" || userRole === "officer") &&
    ["approved", "proof_received", "replanting"].includes(app.status);

  const isStaff = userRole === "officer" || userRole === "committee";

  function getStumpForm(tree) {
    return (
      stumpForms[tree.id] || {
        claimed_tag_no: tree.tag_no || "",
        lat: tree.lat ?? app.parcel?.lat ?? "",
        lng: tree.lng ?? app.parcel?.lng ?? "",
        taken_at: currentLocalDateTimeInput(),
        file: null
      }
    );
  }

  function updateStumpForm(tree, patch) {
    const current = getStumpForm(tree);
    setStumpForms((prev) => ({ ...prev, [tree.id]: { ...current, ...patch } }));
  }

  function fillGps(tree) {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition((pos) => {
      updateStumpForm(tree, {
        lat: Number(pos.coords.latitude.toFixed(6)),
        lng: Number(pos.coords.longitude.toFixed(6))
      });
    });
  }

  async function handleUploadStump(tree) {
    setError("");
    setInfo("");
    const f = getStumpForm(tree);
    if (!f.file) {
      setError(t("proof.errors.fileRequired"));
      return;
    }

    const form = new FormData();
    form.append("kind", "stump");
    form.append("claimed_tag_no", f.claimed_tag_no);
    if (f.lat !== "" && f.lng !== "") {
      form.append("lat", String(f.lat));
      form.append("lng", String(f.lng));
    }
    if (f.taken_at) {
      form.append("taken_at", new Date(f.taken_at).toISOString());
    }
    form.append("file", f.file);

    const idemKey =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID()
        : `stump-${tree.id}-${Date.now()}`;

    setBusy(true);
    try {
      await uploadTreePhoto(tree.id, form, idemKey);
      setInfo(t("proof.uploadSuccess"));
      updateStumpForm(tree, { file: null });
      await onUpdated();
    } catch (err) {
      setError(err?.data?.detail || t("proof.errors.actionFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleFlagAction(flagId, state) {
    setError("");
    setBusy(true);
    try {
      await reviewFlag(flagId, state);
      await onUpdated();
    } catch (err) {
      setError(err?.data?.detail || t("proof.errors.actionFailed"));
    } finally {
      setBusy(false);
    }
  }

  function getSaplingForm(tree) {
    return (
      saplingForms[tree.id] || {
        species: tree.species || "",
        planted_on: todayIso()
      }
    );
  }

  async function handleAddSapling(tree) {
    setError("");
    const f = getSaplingForm(tree);
    setBusy(true);
    try {
      await recordSapling(tree.id, f.species, f.planted_on);
      await onUpdated();
    } catch (err) {
      setError(err?.data?.detail || t("proof.errors.actionFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleCheck(checkId, alive) {
    setError("");
    const form = new FormData();
    form.append("alive", alive ? "true" : "false");
    form.append("checked_on", todayIso());
    if (checkPhotos[checkId]) {
      form.append("file", checkPhotos[checkId]);
      form.append("taken_at", new Date().toISOString());
    }
    setBusy(true);
    try {
      await recordSaplingCheck(checkId, form);
      await onUpdated();
    } catch (err) {
      setError(err?.data?.detail || t("proof.errors.actionFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleTransition(fn) {
    setError("");
    setBusy(true);
    try {
      await fn(app.id);
      await onUpdated();
    } catch (err) {
      setError(err?.data?.detail || t("proof.errors.actionFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack">
      <h3>{t("proof.heading")}</h3>
      {error && (
        <div className="error-box" role="alert">
          <p className="error">{error}</p>
        </div>
      )}
      {info && <div className="info-box">{info}</div>}

      {(app.trees || []).map((tree) => {
        const sf = getStumpForm(tree);
        const sapForm = getSaplingForm(tree);
        const stumpPhotos = (tree.photos || []).filter((p) => p.kind === "stump");

        return (
          <div key={tree.id} className="subcard stack">
            <p>
              <strong>{tree.tag_no || "-"}</strong> — {tree.species} ({tree.girth_cm || "-"} cm)
            </p>

            {stumpPhotos.map((photo) => (
              <div key={photo.id} className="case-item stack">
                <div className="row-between">
                  <span className="badge">{photo.stump_detection || t("proof.notChecked")}</span>
                  <span className="muted">{photo.received_at_ist}</span>
                </div>
                <img
                  src={photo.download_url}
                  alt={tree.tag_no || tree.species}
                  className="evidence-photo"
                />
                <div>
                  <strong>{t("proof.flagsHeading")}</strong>
                  {photo.flags && photo.flags.length > 0 ? (
                    <ul className="plain-list" style={{ marginTop: 6 }}>
                      {photo.flags.map((flag) => (
                        <li key={flag.id} className="stack">
                          <div className="row-between">
                            <span className="error">
                              {t(`proof.flagTypes.${flag.type}`, flag.type)}
                            </span>
                            <span className="badge">
                              {t(`proof.flagStates.${flag.state}`, flag.state)}
                            </span>
                          </div>
                          <span className="muted">{flag.reason}</span>
                          {isStaff && flag.state === "open" && (
                            <div className="action-bar">
                              <button
                                type="button"
                                className="btn-secondary"
                                disabled={busy}
                                onClick={() => handleFlagAction(flag.id, "confirmed")}
                              >
                                {t("proof.confirmFlag")}
                              </button>
                              <button
                                type="button"
                                className="btn-secondary"
                                disabled={busy}
                                onClick={() => handleFlagAction(flag.id, "dismissed")}
                              >
                                {t("proof.dismissFlag")}
                              </button>
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">{t("proof.noFlags")}</p>
                  )}
                </div>
              </div>
            ))}

            {canUploadProof && (
              <div className="case-item stack">
                <strong>{t("proof.stumpUploadTitle")}</strong>
                <label>
                  <span>{t("proof.claimedTag")}</span>
                  <input
                    type="text"
                    value={sf.claimed_tag_no}
                    onChange={(e) => updateStumpForm(tree, { claimed_tag_no: e.target.value })}
                  />
                </label>
                <div className="row-between">
                  <span>{t("apply.mapHeading")}</span>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => fillGps(tree)}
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
                      value={sf.lat}
                      onChange={(e) => updateStumpForm(tree, { lat: e.target.value })}
                    />
                  </label>
                  <label>
                    <span>{t("apply.lngLabel")}</span>
                    <input
                      type="number"
                      step="0.000001"
                      value={sf.lng}
                      onChange={(e) => updateStumpForm(tree, { lng: e.target.value })}
                    />
                  </label>
                </div>
                <label>
                  <span>{t("proof.takenAt")}</span>
                  <input
                    type="datetime-local"
                    value={sf.taken_at}
                    onChange={(e) => updateStumpForm(tree, { taken_at: e.target.value })}
                  />
                </label>
                <label className="file-label">
                  <span>{t("proof.stumpPhotoFile")}</span>
                  <input
                    type="file"
                    accept="image/jpeg,image/png"
                    capture="environment"
                    onChange={(e) => updateStumpForm(tree, { file: e.target.files?.[0] || null })}
                  />
                </label>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busy}
                  onClick={() => handleUploadStump(tree)}
                >
                  {t("proof.uploadStumpBtn")}
                </button>
              </div>
            )}

            <div className="case-item stack">
              <strong>{t("proof.saplingHeading")}</strong>
              {(tree.saplings || []).map((sap) => (
                <div key={sap.id} className="subcard stack">
                  <p>
                    <strong>{sap.species}</strong> — {t("proof.plantedOn")}: {sap.planted_on}
                  </p>
                  <ul className="case-list">
                    {(sap.checks || []).map((chk) => (
                      <li key={chk.id} className="case-item stack">
                        <div className="row-between">
                          <strong>
                            {t("proof.checkInterval", { months: chk.month_interval })}
                          </strong>
                          <span className={`badge ${chk.checked_on ? "badge-ok" : ""}`}>
                            {chk.checked_on
                              ? chk.alive
                                ? t("proof.aliveYes")
                                : t("proof.aliveNo")
                              : t("proof.pendingCheck")}
                          </span>
                        </div>
                        <p className="muted">
                          {t("proof.dueOn")}: {chk.due_on}
                          {chk.checked_on ? ` | ${t("proof.checkedOn")}: ${chk.checked_on}` : ""}
                        </p>
                        {userRole === "officer" && !chk.checked_on && (
                          <div className="stack">
                            <label className="file-label">
                              <span>{t("proof.saplingPhotoOptional")}</span>
                              <input
                                type="file"
                                accept="image/jpeg,image/png"
                                onChange={(e) =>
                                  setCheckPhotos((prev) => ({
                                    ...prev,
                                    [chk.id]: e.target.files?.[0] || null
                                  }))
                                }
                              />
                            </label>
                            <div className="action-bar">
                              <button
                                type="button"
                                className="btn-primary"
                                disabled={busy}
                                onClick={() => handleCheck(chk.id, true)}
                              >
                                {t("proof.markAlive")}
                              </button>
                              <button
                                type="button"
                                className="btn-danger-outline"
                                disabled={busy}
                                onClick={() => handleCheck(chk.id, false)}
                              >
                                {t("proof.markDead")}
                              </button>
                            </div>
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}

              {canUploadProof && (
                <div className="stack">
                  <div className="two-col">
                    <label>
                      <span>{t("proof.saplingSpecies")}</span>
                      <input
                        type="text"
                        value={sapForm.species}
                        onChange={(e) =>
                          setSaplingForms((prev) => ({
                            ...prev,
                            [tree.id]: { ...sapForm, species: e.target.value }
                          }))
                        }
                      />
                    </label>
                    <label>
                      <span>{t("proof.plantedOn")}</span>
                      <input
                        type="date"
                        value={sapForm.planted_on}
                        onChange={(e) =>
                          setSaplingForms((prev) => ({
                            ...prev,
                            [tree.id]: { ...sapForm, planted_on: e.target.value }
                          }))
                        }
                      />
                    </label>
                  </div>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={busy}
                    onClick={() => handleAddSapling(tree)}
                  >
                    {t("proof.addSaplingBtn")}
                  </button>
                </div>
              )}
            </div>
          </div>
        );
      })}

      {userRole === "officer" && app.status === "proof_received" && (
        <button
          type="button"
          className="btn-primary"
          disabled={busy}
          onClick={() => handleTransition(startReplanting)}
        >
          {t("proof.startReplantingBtn")}
        </button>
      )}

      {isStaff && app.status === "replanting" && (
        <button
          type="button"
          className="btn-primary"
          disabled={busy}
          onClick={() => handleTransition(closeApplication)}
        >
          {t("proof.closeCaseBtn")}
        </button>
      )}
    </section>
  );
}
