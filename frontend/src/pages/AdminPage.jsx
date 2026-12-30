import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  createAdminUser,
  fetchAdminAuditLogs,
  fetchAdminSettings,
  fetchAdminUsers,
  updateAdminSetting,
  updateAdminUser
} from "../api/client";

export default function AdminPage({ onBack }) {
  const { t } = useTranslation();
  const [tab, setTab] = useState("users");
  const [users, setUsers] = useState([]);
  const [settings, setSettings] = useState([]);
  const [logs, setLogs] = useState([]);
  const [settingDrafts, setSettingDrafts] = useState({});

  const [newName, setNewName] = useState("");
  const [newMobile, setNewMobile] = useState("");
  const [newRole, setNewRole] = useState("applicant");
  const [newPassword, setNewPassword] = useState("");

  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function loadAll() {
    try {
      const [uRes, sRes, lRes] = await Promise.all([
        fetchAdminUsers(),
        fetchAdminSettings(),
        fetchAdminAuditLogs()
      ]);
      setUsers(uRes.results || []);
      const sList = sRes.results || [];
      setSettings(sList);
      const map = {};
      for (const s of sList) {
        map[s.key] = JSON.stringify(s.value);
      }
      setSettingDrafts(map);
      setLogs(lRes.results || []);
    } catch {
      setError(t("admin.errors.actionFailed"));
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function handleCreateUser(e) {
    e.preventDefault();
    setError("");
    setMessage("");
    try {
      await createAdminUser({
        name: newName,
        mobile: newMobile,
        role: newRole,
        password: newPassword,
        active: true
      });
      setNewName("");
      setNewMobile("");
      setNewPassword("");
      setMessage(t("admin.userSaved"));
      await loadAll();
    } catch (err) {
      setError(err?.data?.detail || t("admin.errors.actionFailed"));
    }
  }

  async function handleToggleActive(u) {
    setError("");
    setMessage("");
    try {
      await updateAdminUser(u.id, { active: !u.active });
      setMessage(t("admin.userSaved"));
      await loadAll();
    } catch (err) {
      setError(err?.data?.detail || t("admin.errors.actionFailed"));
    }
  }

  async function handleChangeRole(u, role) {
    setError("");
    setMessage("");
    try {
      await updateAdminUser(u.id, { role });
      setMessage(t("admin.userSaved"));
      await loadAll();
    } catch (err) {
      setError(err?.data?.detail || t("admin.errors.actionFailed"));
    }
  }

  async function handleSaveSetting(key) {
    setError("");
    setMessage("");
    let parsed;
    try {
      parsed = JSON.parse(settingDrafts[key]);
    } catch {
      setError(t("admin.errors.invalidJson"));
      return;
    }

    try {
      await updateAdminSetting(key, parsed);
      setMessage(t("admin.settingSaved", { key }));
      await loadAll();
    } catch (err) {
      setError(err?.data?.detail || t("admin.errors.actionFailed"));
    }
  }

  return (
    <div className="stack">
      <div className="row-between">
        <button type="button" className="btn-secondary" onClick={onBack}>
          {t("app.backToList")}
        </button>
      </div>

      <section className="card stack">
        <h2>{t("admin.heading")}</h2>
        <div className="action-bar">
          <button
            type="button"
            className={tab === "users" ? "btn-primary" : "btn-secondary"}
            onClick={() => setTab("users")}
          >
            {t("admin.tabs.users")}
          </button>
          <button
            type="button"
            className={tab === "settings" ? "btn-primary" : "btn-secondary"}
            onClick={() => setTab("settings")}
          >
            {t("admin.tabs.settings")}
          </button>
          <button
            type="button"
            className={tab === "audit" ? "btn-primary" : "btn-secondary"}
            onClick={() => setTab("audit")}
          >
            {t("admin.tabs.audit")}
          </button>
        </div>
      </section>

      {error && (
        <section className="card error-box" role="alert">
          <p className="error">{error}</p>
        </section>
      )}
      {message && <section className="card info-box">{message}</section>}

      {tab === "users" && (
        <>
          <section className="card stack">
            <h3>{t("admin.createUser")}</h3>
            <form onSubmit={handleCreateUser} className="stack">
              <label>
                <span>{t("admin.nameLabel")}</span>
                <input
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  required
                />
              </label>
              <label>
                <span>{t("auth.mobileLabel")}</span>
                <input
                  type="tel"
                  value={newMobile}
                  onChange={(e) => setNewMobile(e.target.value)}
                  required
                />
              </label>
              <label>
                <span>{t("auth.roleLabel")}</span>
                <select value={newRole} onChange={(e) => setNewRole(e.target.value)}>
                  <option value="applicant">{t("roles.applicant")}</option>
                  <option value="officer">{t("roles.officer")}</option>
                  <option value="committee">{t("roles.committee")}</option>
                  <option value="admin">{t("roles.admin")}</option>
                </select>
              </label>
              <label>
                <span>{t("auth.passwordLabel")}</span>
                <input
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  required
                  minLength={8}
                />
              </label>
              <button type="submit" className="btn-primary">
                {t("admin.createUser")}
              </button>
            </form>
          </section>

          <section className="card stack">
            <h3>{t("admin.tabs.users")}</h3>
            <ul className="case-list">
              {users.map((u) => (
                <li key={u.id} className="case-item stack">
                  <div className="row-between">
                    <strong>
                      {u.name} ({u.mobile})
                    </strong>
                    <span className={`badge ${u.active ? "badge-ok" : ""}`}>
                      {u.active ? t("admin.activeLabel") : t("admin.inactiveLabel")}
                    </span>
                  </div>
                  <div className="action-bar">
                    <select
                      aria-label={t("auth.roleLabel")}
                      value={u.role}
                      onChange={(e) => handleChangeRole(u, e.target.value)}
                    >
                      <option value="applicant">{t("roles.applicant")}</option>
                      <option value="officer">{t("roles.officer")}</option>
                      <option value="committee">{t("roles.committee")}</option>
                      <option value="admin">{t("roles.admin")}</option>
                    </select>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => handleToggleActive(u)}
                    >
                      {t("admin.toggleActive")}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      {tab === "settings" && (
        <section className="card stack">
          <h3>{t("admin.tabs.settings")}</h3>
          <ul className="case-list">
            {settings.map((s) => (
              <li key={s.key} className="case-item stack">
                <div className="row-between">
                  <strong>{s.key}</strong>
                  {s.is_placeholder && (
                    <span className="badge">{t("admin.placeholderBadge")}</span>
                  )}
                </div>
                {s.description && <p className="muted">{s.description}</p>}
                <textarea
                  rows={2}
                  value={settingDrafts[s.key] ?? ""}
                  onChange={(e) =>
                    setSettingDrafts((prev) => ({ ...prev, [s.key]: e.target.value }))
                  }
                />
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => handleSaveSetting(s.key)}
                >
                  {t("admin.saveSetting")}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {tab === "audit" && (
        <section className="card stack">
          <h3>{t("admin.tabs.audit")}</h3>
          <ul className="case-list">
            {logs.map((entry) => (
              <li key={entry.id} className="case-item stack">
                <div className="row-between">
                  <strong>
                    {entry.action} — {entry.record}
                  </strong>
                  <span className="muted">{entry.at_ist}</span>
                </div>
                {entry.actor_name && (
                  <p className="muted">
                    {entry.actor_name} ({entry.actor_role})
                  </p>
                )}
                {entry.reason && <p>{entry.reason}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
