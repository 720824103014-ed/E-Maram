# Architecture & Design Decisions

## 2026-12-27 — Phase 1 Decisions
1. **Dockerized GeoDjango + PostGIS + WeasyPrint**:
   - Decision: Run `postgis/postgis:16-3.4` (`platform: linux/amd64`), Django/GeoDjango/WeasyPrint inside `backend` container, and Vite/React inside `frontend` container via `docker compose up --build`.
   - Reason: Avoids manual GDAL, PROJ, and Pango/Cairo library installation across Windows, macOS, and Linux, and supports Apple Silicon Macs via `linux/amd64`.
2. **Custom User Model (`accounts.User`) with `mobile` as Login Identifier**:
   - Decision: Implement a custom `User` model (`name`, `mobile`, `role`, `active`) from the initial migration using `mobile` as `USERNAME_FIELD`.
   - Reason: Matches the agreed data model (`User (name, mobile, role, active)`) and avoids costly user-table migrations later.
3. **Session + CSRF Authentication Behind Vite `/api` Proxy**:
   - Decision: Use Django session cookies with CSRF protection (`/api/auth/csrf/`, `/api/auth/login/`, `/api/auth/logout/`, `/api/auth/me/`) and proxy `/api` through Vite (`http://localhost:5173/api` -> `http://backend:8000/api`).
   - Reason: Keeps frontend and API same-origin in local development without JWT storage complexity or extra CORS dependencies.
4. **Return 404 on Unauthorized Case Access**:
   - Decision: Filter `get_queryset()` by role/ownership and return `404` when requesting another user's case.
   - Reason: Prevents leaking whether a case ID exists to unauthorized users.
5. **All 15 Core Models Created in Phase 1**:
   - Decision: Create the complete schema (`User`, `LandParcel`, `Application`, `Tree`, `TreeBlock`, `Document`, `Inspection`, `Decision`, `Permit`, `Photo`, `Flag`, `Sapling`, `SaplingCheck`, `Report`, `AuditLog`, `Setting`) in Phase 1 migrations.
   - Reason: Establishes stable foreign keys and constraints early so later phases only add endpoints and UI.
