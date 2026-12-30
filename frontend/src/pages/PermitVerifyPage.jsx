import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { verifyPermit } from "../api/client";

function formatIst(isoString) {
  if (!isoString) return "";
  return new Date(isoString).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short"
  });
}

export default function PermitVerifyPage({ initialToken = "", onBackHome }) {
  const { t, i18n } = useTranslation();
  const [token, setToken] = useState(initialToken);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);

  async function runVerify(targetToken) {
    const clean = (targetToken || "").trim();
    if (!clean) return;
    setLoading(true);
    try {
      const res = await verifyPermit(clean);
      setResult(res.data);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (initialToken) {
      runVerify(initialToken);
    }
  }, [initialToken]);

  const statusKey = result?.status || "unknown";
  const statusStyle =
    statusKey === "valid" ? "ok" : statusKey === "checking" ? "checking" : "error";

  return (
    <main className="page">
      <header className="topbar">
        <div className="min-w-0">
          <h1>{t("permit.verifyHeading")}</h1>
          <p className="subtitle">{t("permit.privacyNote")}</p>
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

      <section className="card stack">
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            runVerify(token);
          }}
        >
          <label>
            <span>{t("permit.tokenInputLabel")}</span>
            <input
              type="text"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              required
            />
          </label>
          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? t("health.checking") : t("permit.checkBtn")}
          </button>
        </form>
      </section>

      {result && (
        <section className="card stack">
          <div className="row-between">
            <span className={`status-pill ${statusStyle}`}>
              {t(`permit.states.${statusKey}`, statusKey.toUpperCase())}
            </span>
            {result.is_sample && <span className="badge">{t("cases.sampleTag")}</span>}
          </div>

          {statusKey === "unknown" ? (
            <p>{t("permit.unknownDetail")}</p>
          ) : (
            <div className="stack">
              <p>
                <strong>{t("permit.number")}:</strong> {result.permit_number}
              </p>
              <p>
                <strong>{t("permit.validUntil")}:</strong> {formatIst(result.valid_until_ist)}
              </p>
              <p>
                <strong>{t("permit.approvedTrees")}:</strong> {result.tree_count}
              </p>
              <p>
                <strong>{t("permit.village")}:</strong> {result.village}
              </p>
            </div>
          )}
        </section>
      )}
    </main>
  );
}
