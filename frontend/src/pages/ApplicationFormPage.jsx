import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import PlotMap from "../components/PlotMap";
import {
  createApplication,
  deleteDocument,
  fetchApplication,
  fetchApplicationConfig,
  submitApplication,
  updateApplication,
  uploadDocument
} from "../api/client";

const ALLOWED_EXTENSIONS = [".jpg", ".jpeg", ".png", ".pdf"];

function formatClockTime() {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function ApplicationFormPage({ applicationId, onSavedOrSubmitted, onBack }) {
  const { t } = useTranslation();
  const [step, setStep] = useState(1);
  const [draftId, setDraftId] = useState(applicationId || null);
  const [config, setConfig] = useState({
    required_documents: ["ownership_patta", "chitta_adangal", "id_proof"],
    max_upload_size_mb: 5
  });

  const [village, setVillage] = useState("");
  const [surveyNo, setSurveyNo] = useState("");
  const [lat, setLat] = useState("");
  const [lng, setLng] = useState("");
  const [reason, setReason] = useState("");
  const [trees, setTrees] = useState([]);
  const [treeBlocks, setTreeBlocks] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [resubmitNote, setResubmitNote] = useState("");
  const [status, setStatus] = useState("draft");

  const [errors, setErrors] = useState([]);
  const [gpsMessage, setGpsMessage] = useState("");
  const [draftSavedMsg, setDraftSavedMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploadingType, setUploadingType] = useState("");

  useEffect(() => {
    fetchApplicationConfig()
      .then((cfg) => setConfig(cfg))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!applicationId) return;
    fetchApplication(applicationId)
      .then((app) => {
        setDraftId(app.id);
        setStatus(app.status);
        setVillage(app.parcel?.village || "");
        setSurveyNo(app.parcel?.survey_no || "");
        setLat(app.parcel?.lat ?? "");
        setLng(app.parcel?.lng ?? "");
        setReason(app.reason || "");
        setTrees(
          (app.trees || []).map((tr) => ({
            species: tr.species || "",
            girth_cm: tr.girth_cm ?? ""
          }))
        );
        setTreeBlocks(
          (app.tree_blocks || []).map((b) => ({
            species: b.species || "",
            count: b.count ?? 1,
            area: b.area ?? ""
          }))
        );
        setDocuments(app.documents || []);
      })
      .catch(() => {
        setErrors([t("apply.errors.saveFailed")]);
      });
  }, [applicationId, t]);

  const totalTreesCount =
    trees.length +
    treeBlocks.reduce((acc, b) => acc + (Number.parseInt(b.count, 10) || 0), 0);

  function buildPayload() {
    const parsedLat = lat === "" ? null : Number(lat);
    const parsedLng = lng === "" ? null : Number(lng);
    return {
      parcel: {
        village: village.trim(),
        survey_no: surveyNo.trim(),
        lat: Number.isFinite(parsedLat) ? parsedLat : null,
        lng: Number.isFinite(parsedLng) ? parsedLng : null
      },
      reason: reason.trim(),
      trees: trees
        .filter((tr) => tr.species.trim() !== "" || tr.girth_cm !== "")
        .map((tr) => ({
          species: tr.species.trim(),
          girth_cm: tr.girth_cm === "" ? null : Number(tr.girth_cm)
        })),
      tree_blocks: treeBlocks
        .filter((b) => b.species.trim() !== "" || b.area !== "")
        .map((b) => ({
          species: b.species.trim(),
          count: Number.parseInt(b.count, 10) || 0,
          area: Number(b.area) || 0
        }))
    };
  }

  function validateStep(targetStep) {
    const list = [];
    if (targetStep === 1 || targetStep === 4) {
      if (!village.trim()) list.push(t("apply.errors.villageRequired"));
      if (!surveyNo.trim()) list.push(t("apply.errors.surveyRequired"));
      const latNum = Number(lat);
      const lngNum = Number(lng);
      if (
        lat === "" ||
        lng === "" ||
        !Number.isFinite(latNum) ||
        !Number.isFinite(lngNum) ||
        latNum < -90 ||
        latNum > 90 ||
        lngNum < -180 ||
        lngNum > 180
      ) {
        list.push(t("apply.errors.pinRequired"));
      }
    }

    if (targetStep === 2 || targetStep === 4) {
      if (!reason.trim()) list.push(t("apply.errors.reasonRequired"));
      if (trees.length === 0 && treeBlocks.length === 0) {
        list.push(t("apply.errors.treesRequired"));
      }
      for (const tr of trees) {
        if (!tr.species.trim()) {
          list.push(t("apply.errors.speciesRequired"));
          break;
        }
        if (tr.girth_cm !== "" && Number(tr.girth_cm) <= 0) {
          list.push(t("apply.errors.girthInvalid"));
          break;
        }
      }
      for (const b of treeBlocks) {
        if (!b.species.trim()) {
          list.push(t("apply.errors.speciesRequired"));
          break;
        }
        if (!Number.isInteger(Number(b.count)) || Number(b.count) < 1) {
          list.push(t("apply.errors.blockCountInvalid"));
          break;
        }
        if (!Number.isFinite(Number(b.area)) || Number(b.area) <= 0) {
          list.push(t("apply.errors.blockAreaInvalid"));
          break;
        }
      }
    }

    if (targetStep === 3 || targetStep === 4) {
      const uploadedTypes = new Set(documents.map((d) => d.type));
      const missing = (config.required_documents || []).filter((dt) => !uploadedTypes.has(dt));
      if (missing.length > 0) {
        const labels = missing.map((m) => t(`docTypes.${m}`, m)).join(", ");
        list.push(t("apply.errors.docsMissing", { docs: labels }));
      }
    }

    return list;
  }

  async function saveDraftToServer() {
    setBusy(true);
    setErrors([]);
    try {
      const payload = buildPayload();
      const saved = draftId
        ? await updateApplication(draftId, payload)
        : await createApplication(payload);
      setDraftId(saved.id);
      setDocuments(saved.documents || documents);
      setDraftSavedMsg(t("apply.draftSaved", { time: formatClockTime() }));
      return saved;
    } catch (err) {
      const serverMsg = err?.data?.detail;
      setErrors([serverMsg || t("apply.errors.saveFailed")]);
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function handleNext() {
    const stepErrors = validateStep(step);
    if (stepErrors.length > 0) {
      setErrors(stepErrors);
      return;
    }
    const saved = await saveDraftToServer();
    if (saved) {
      setStep((s) => Math.min(4, s + 1));
    }
  }

  function handleUseGps() {
    setGpsMessage("");
    if (!navigator.geolocation) {
      setGpsMessage(t("apply.gpsUnavailable"));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLat(Number(pos.coords.latitude.toFixed(6)));
        setLng(Number(pos.coords.longitude.toFixed(6)));
      },
      () => setGpsMessage(t("apply.gpsUnavailable")),
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }

  async function handleFileSelect(docType, event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    setErrors([]);
    const lowerName = file.name.toLowerCase();
    const hasAllowedExt = ALLOWED_EXTENSIONS.some((ext) => lowerName.endsWith(ext));
    if (!hasAllowedExt) {
      setErrors([t("apply.errors.fileBadType")]);
      return;
    }
    const maxBytes = (config.max_upload_size_mb || 5) * 1024 * 1024;
    if (file.size > maxBytes) {
      setErrors([t("apply.errors.fileTooBig", { mb: config.max_upload_size_mb || 5 })]);
      return;
    }

    let currentId = draftId;
    if (!currentId) {
      const created = await saveDraftToServer();
      if (!created) return;
      currentId = created.id;
    }

    setUploadingType(docType);
    try {
      const createdDoc = await uploadDocument(currentId, docType, file);
      setDocuments((prev) => [...prev, createdDoc]);
    } catch (err) {
      setErrors([err?.data?.detail || t("apply.errors.uploadFailed")]);
    } finally {
      setUploadingType("");
    }
  }

  async function handleDeleteDoc(docId) {
    if (!draftId) return;
    setErrors([]);
    try {
      await deleteDocument(draftId, docId);
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
    } catch {
      setErrors([t("apply.errors.saveFailed")]);
    }
  }

  async function handleSubmit() {
    const allErrors = validateStep(4);
    if (allErrors.length > 0) {
      setErrors(allErrors);
      return;
    }

    const saved = await saveDraftToServer();
    if (!saved) return;

    setBusy(true);
    setErrors([]);
    try {
      const submitted = await submitApplication(saved.id, resubmitNote);
      onSavedOrSubmitted(submitted.id);
    } catch (err) {
      const fieldErrors = err?.data?.errors ? Object.values(err.data.errors) : [];
      setErrors(
        fieldErrors.length > 0
          ? fieldErrors
          : [err?.data?.detail || t("apply.errors.submitFailed")]
      );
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
        <span className="step-pill">{t("apply.stepCounter", { current: step })}</span>
      </div>

      <section className="card">
        <h2>{draftId ? t("apply.editTitle") : t("apply.title")}</h2>
        <div className="step-tabs" aria-label="Application steps">
          {[
            { num: 1, label: t("apply.steps.land") },
            { num: 2, label: t("apply.steps.trees") },
            { num: 3, label: t("apply.steps.documents") },
            { num: 4, label: t("apply.steps.review") }
          ].map((item) => (
            <button
              key={item.num}
              type="button"
              className={`step-tab ${step === item.num ? "active" : ""}`}
              onClick={() => setStep(item.num)}
            >
              {item.num}. {item.label}
            </button>
          ))}
        </div>
      </section>

      {errors.length > 0 && (
        <section className="card error-box" role="alert">
          <p className="error">{t("apply.errors.fixBeforeNext")}</p>
          <ul className="error-list">
            {errors.map((err, idx) => (
              <li key={idx}>{err}</li>
            ))}
          </ul>
        </section>
      )}

      {step === 1 && (
        <section className="card stack">
          <label>
            <span>{t("apply.village")} *</span>
            <input
              type="text"
              value={village}
              placeholder={t("apply.villagePlaceholder")}
              onChange={(e) => setVillage(e.target.value)}
            />
          </label>

          <label>
            <span>{t("apply.surveyNo")} *</span>
            <input
              type="text"
              value={surveyNo}
              placeholder={t("apply.surveyNoPlaceholder")}
              onChange={(e) => setSurveyNo(e.target.value)}
            />
          </label>

          <div className="info-box">
            <strong>{t("apply.surveyHelpTitle")}</strong>
            <p>{t("apply.surveyHelpText")}</p>
          </div>

          <div className="stack">
            <div className="row-between">
              <strong>{t("apply.mapHeading")} *</strong>
              <button type="button" className="btn-secondary" onClick={handleUseGps}>
                {t("apply.useGps")}
              </button>
            </div>
            <p className="muted">{t("apply.mapHelp")}</p>
            {gpsMessage && <p className="warning-box">{gpsMessage}</p>}
            <PlotMap
              lat={lat}
              lng={lng}
              onChange={(newLat, newLng) => {
                setLat(newLat);
                setLng(newLng);
              }}
            />
            <div className="two-col">
              <label>
                <span>{t("apply.latLabel")}</span>
                <input
                  type="number"
                  step="0.000001"
                  value={lat}
                  onChange={(e) => setLat(e.target.value)}
                />
              </label>
              <label>
                <span>{t("apply.lngLabel")}</span>
                <input
                  type="number"
                  step="0.000001"
                  value={lng}
                  onChange={(e) => setLng(e.target.value)}
                />
              </label>
            </div>
          </div>
        </section>
      )}

      {step === 2 && (
        <section className="card stack">
          <label>
            <span>{t("apply.reason")} *</span>
            <textarea
              rows={3}
              value={reason}
              placeholder={t("apply.reasonPlaceholder")}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>

          <div className="info-box">
            <strong>{t("apply.totalTrees", { count: totalTreesCount })}</strong>
          </div>

          <div className="stack">
            <div className="row-between">
              <h3>{t("apply.singleTreesHeading")}</h3>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setTrees((prev) => [...prev, { species: "", girth_cm: "" }])}
              >
                {t("apply.addTree")}
              </button>
            </div>
            {trees.map((tree, idx) => (
              <div key={idx} className="subcard stack">
                <label>
                  <span>{t("apply.species")} *</span>
                  <input
                    type="text"
                    value={tree.species}
                    placeholder={t("apply.speciesPlaceholder")}
                    onChange={(e) =>
                      setTrees((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, species: e.target.value } : item))
                      )
                    }
                  />
                </label>
                <label>
                  <span>{t("apply.girthCm")}</span>
                  <input
                    type="number"
                    step="0.1"
                    value={tree.girth_cm}
                    onChange={(e) =>
                      setTrees((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, girth_cm: e.target.value } : item))
                      )
                    }
                  />
                </label>
                <button
                  type="button"
                  className="btn-danger-outline"
                  onClick={() => setTrees((prev) => prev.filter((_, i) => i !== idx))}
                >
                  {t("apply.remove")}
                </button>
              </div>
            ))}
          </div>

          <div className="stack">
            <div className="row-between">
              <h3>{t("apply.treeBlocksHeading")}</h3>
              <button
                type="button"
                className="btn-secondary"
                onClick={() =>
                  setTreeBlocks((prev) => [...prev, { species: "", count: 10, area: "1.0" }])
                }
              >
                {t("apply.addBlock")}
              </button>
            </div>
            <p className="muted">{t("apply.treeBlocksHelp")}</p>
            {treeBlocks.map((block, idx) => (
              <div key={idx} className="subcard stack">
                <label>
                  <span>{t("apply.species")} *</span>
                  <input
                    type="text"
                    value={block.species}
                    placeholder={t("apply.speciesPlaceholder")}
                    onChange={(e) =>
                      setTreeBlocks((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, species: e.target.value } : item))
                      )
                    }
                  />
                </label>
                <div className="two-col">
                  <label>
                    <span>{t("apply.treeCount")} *</span>
                    <input
                      type="number"
                      min="1"
                      value={block.count}
                      onChange={(e) =>
                        setTreeBlocks((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, count: e.target.value } : item))
                        )
                      }
                    />
                  </label>
                  <label>
                    <span>{t("apply.area")} *</span>
                    <input
                      type="number"
                      step="0.01"
                      value={block.area}
                      onChange={(e) =>
                        setTreeBlocks((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, area: e.target.value } : item))
                        )
                      }
                    />
                  </label>
                </div>
                <button
                  type="button"
                  className="btn-danger-outline"
                  onClick={() => setTreeBlocks((prev) => prev.filter((_, i) => i !== idx))}
                >
                  {t("apply.remove")}
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {step === 3 && (
        <section className="card stack">
          <div className="info-box">
            <p>{t("apply.docsPlaceholderNote")}</p>
            <p>
              <strong>{t("apply.uploadLimitNote", { mb: config.max_upload_size_mb || 5 })}</strong>
            </p>
          </div>

          {(config.required_documents || []).map((docType) => {
            const matching = documents.filter((d) => d.type === docType);
            return (
              <div key={docType} className="subcard stack">
                <div className="row-between">
                  <strong>{t(`docTypes.${docType}`, docType)}</strong>
                  <span className={`badge ${matching.length > 0 ? "badge-ok" : ""}`}>
                    {matching.length > 0 ? t("apply.uploaded") : t("apply.missingBadge")}
                  </span>
                </div>
                <label className="file-label">
                  <span>
                    {uploadingType === docType ? t("apply.uploading") : t("apply.uploadDoc")}
                  </span>
                  <input
                    type="file"
                    accept=".jpg,.jpeg,.png,.pdf"
                    disabled={uploadingType !== ""}
                    onChange={(e) => handleFileSelect(docType, e)}
                  />
                </label>
                {matching.map((doc) => (
                  <div key={doc.id} className="row-between doc-row">
                    <span className="doc-name">{doc.filename}</span>
                    <button
                      type="button"
                      className="btn-danger-outline"
                      onClick={() => handleDeleteDoc(doc.id)}
                    >
                      {t("apply.deleteDoc")}
                    </button>
                  </div>
                ))}
              </div>
            );
          })}

          <div className="subcard stack">
            <strong>{t("apply.extraDocHeading")}</strong>
            <label className="file-label">
              <span>
                {uploadingType === "other" ? t("apply.uploading") : t("apply.uploadDoc")}
              </span>
              <input
                type="file"
                accept=".jpg,.jpeg,.png,.pdf"
                disabled={uploadingType !== ""}
                onChange={(e) => handleFileSelect("other", e)}
              />
            </label>
            {documents
              .filter((d) => d.type === "other")
              .map((doc) => (
                <div key={doc.id} className="row-between doc-row">
                  <span className="doc-name">{doc.filename}</span>
                  <button
                    type="button"
                    className="btn-danger-outline"
                    onClick={() => handleDeleteDoc(doc.id)}
                  >
                    {t("apply.deleteDoc")}
                  </button>
                </div>
              ))}
          </div>
        </section>
      )}

      {step === 4 && (
        <section className="card stack">
          <h3>{t("apply.reviewHeading")}</h3>
          <div className="subcard stack">
            <p>
              <strong>{t("apply.village")}:</strong> {village || "-"}
            </p>
            <p>
              <strong>{t("apply.surveyNo")}:</strong> {surveyNo || "-"}
            </p>
            <p>
              <strong>{t("apply.mapHeading")}:</strong>{" "}
              {lat !== "" && lng !== "" ? `${lat}, ${lng}` : t("apply.noPinSet")}
            </p>
            <p>
              <strong>{t("apply.reason")}:</strong> {reason || "-"}
            </p>
            <p>
              <strong>{t("apply.totalTrees", { count: totalTreesCount })}</strong>
            </p>
          </div>

          <div className="subcard stack">
            <strong>{t("apply.steps.documents")}</strong>
            {documents.length === 0 ? (
              <p className="muted">{t("apply.noDocsUploaded")}</p>
            ) : (
              <ul className="plain-list">
                {documents.map((d) => (
                  <li key={d.id}>
                    {t(`docTypes.${d.type}`, d.type)}: {d.filename}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {status === "sent_back" && (
            <label>
              <span>{t("apply.resubmitNote")}</span>
              <textarea
                rows={2}
                value={resubmitNote}
                onChange={(e) => setResubmitNote(e.target.value)}
              />
            </label>
          )}
        </section>
      )}

      <section className="card stack">
        {draftSavedMsg && <p className="muted">{draftSavedMsg}</p>}
        <div className="action-bar">
          <button
            type="button"
            className="btn-secondary"
            disabled={busy}
            onClick={saveDraftToServer}
          >
            {busy ? t("apply.saving") : t("apply.saveDraft")}
          </button>

          <div className="action-bar">
            {step > 1 && (
              <button
                type="button"
                className="btn-secondary"
                disabled={busy}
                onClick={() => {
                  setErrors([]);
                  setStep((s) => s - 1);
                }}
              >
                {t("apply.previous")}
              </button>
            )}
            {step < 4 ? (
              <button
                type="button"
                className="btn-primary"
                disabled={busy}
                onClick={handleNext}
              >
                {t("apply.next")}
              </button>
            ) : (
              <button
                type="button"
                className="btn-primary"
                disabled={busy}
                onClick={handleSubmit}
              >
                {busy ? t("apply.submitting") : t("apply.submit")}
              </button>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
