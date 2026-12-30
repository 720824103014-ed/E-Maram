import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import PlotMap from "../components/PlotMap";
import { fetchVerifiedPublicReports, submitPublicReport } from "../api/client";

export default function PublicReportPage({ onBackHome }) {
  const { t, i18n } = useTranslation();
  const [lat, setLat] = useState(8.1783);
  const [lng, setLng] = useState(77.4344);
  const [details, setDetails] = useState("");
  const [photo, setPhoto] = useState(null);
  const [verifiedReports, setVerifiedReports] = useState([]);
  const [submittedRef, setSubmittedRef] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetchVerifiedPublicReports()
      .then((res) => setVerifiedReports(res.results || []))
      .catch(() => {});
  }, []);

  function useGps() {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition((pos) => {
      setLat(Number(pos.coords.latitude.toFixed(6)));
      setLng(Number(pos.coords.longitude.toFixed(6)));
    });
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmittedRef("");
    if (!details.trim()) {
      setError(t("report.errors.detailsRequired"));
      return;
    }

    const form = new FormData();
    form.append("lat", String(lat));
    form.append("lng", String(lng));
    form.append("details", details.trim());
    if (photo) form.append("photo", photo);

    setBusy(true);
    try {
      const res = await submitPublicReport(form);
      setSubmittedRef(res.ref);
      setDetails("");
      setPhoto(null);
    } catch (err) {
      if (err.status === 429) {
        setError(t("report.errors.rateLimited"));
      } else {
        setError(err?.data?.detail || t("report.errors.submitFailed"));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page">
      <header className="topbar">
        <div className="min-w-0">
          <h1>{t("report.heading")}</h1>
          <p className="subtitle">{t("report.privacyNote")}</p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => i18n.changeLanguage(i18n.language === "en" ? "ta" : "en")}
        >
          {t("app.languageToggle")}
        </button>
      </header>

      {onBackHome && (
        <div className="row-between" style={{ marginBottom: 12 }}>
          <button type="button" className="btn-secondary" onClick={onBackHome}>
            {t("app.homeLink")}
          </button>
        </div>
      )}

      <section className="card warning-box stack">
        <strong>{t("report.emergencyTitle")}</strong>
        <p>{t("report.emergencyText")}</p>
      </section>

      <section className="card stack">
        <form onSubmit={handleSubmit} className="stack">
          <div className="row-between">
            <strong>{t("report.pinHeading")}</strong>
            <button type="button" className="btn-secondary" onClick={useGps}>
              {t("apply.useGps")}
            </button>
          </div>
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
                required
              />
            </label>
            <label>
              <span>{t("apply.lngLabel")}</span>
              <input
                type="number"
                step="0.000001"
                value={lng}
                onChange={(e) => setLng(e.target.value)}
                required
              />
            </label>
          </div>

          <label>
            <span>{t("report.detailsLabel")} *</span>
            <textarea
              rows={3}
              value={details}
              placeholder={t("report.detailsPlaceholder")}
              onChange={(e) => setDetails(e.target.value)}
              required
            />
          </label>

          <label className="file-label">
            <span>{t("report.photoOptional")}</span>
            <input
              type="file"
              accept="image/jpeg,image/png"
              capture="environment"
              onChange={(e) => setPhoto(e.target.files?.[0] || null)}
            />
          </label>

          {error && <p className="error">{error}</p>}
          {submittedRef && (
            <div className="info-box">
              <strong>{t("report.submittedTitle")}:</strong> {submittedRef}
              <p>{t("report.reviewPendingNote")}</p>
            </div>
          )}

          <button type="submit" className="btn-primary" disabled={busy}>
            {t("report.submitBtn")}
          </button>
        </form>
      </section>

      <section className="card stack">
        <h2>{t("report.verifiedHeading")}</h2>
        {verifiedReports.length === 0 ? (
          <p className="muted">{t("report.verifiedEmpty")}</p>
        ) : (
          <ul className="case-list">
            {verifiedReports.map((r) => (
              <li key={r.ref} className="case-item">
                <strong>{r.ref}</strong>
                <p>{r.details}</p>
                <p className="muted">
                  {r.lat}, {r.lng}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
