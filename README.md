# E-Maram ("From Stump to Sapling")

Digital tree-cutting permission and monitoring platform for Kanniyakumari district.

> **Note:** All default legal rules, fees, time limits, document lists, thresholds, and seeded records are **SAMPLE / PLACEHOLDER** data only. Automated checks and AI output are **flags only**—an officer or committee member always decides.

## Prerequisites

Install **Docker Desktop** (Windows / macOS) or **Docker Engine + Compose** (Linux).
You do **not** need to install Python, GDAL, PostGIS, or WeasyPrint directly on your host machine—everything runs inside Docker containers.

## Quick Start (Fresh Computer)

1. **Copy the environment template**
   - macOS / Linux:
     ```bash
     cp .env.example .env
     ```
   - Windows (PowerShell):
     ```powershell
     Copy-Item .env.example .env
     ```
   Edit `.env` to set your own local DB password, `DJANGO_SECRET_KEY`, and demo passwords. Never commit `.env`.

2. **Start database, backend, and frontend**
   ```bash
   docker compose up --build
   ```
   - Frontend: http://localhost:5173
   - Backend API: http://localhost:8000
   - Public Permit Verify: http://localhost:5173/verify/<token>
   - Public Illegal Cutting Report: http://localhost:5173/report
   - Health check: http://localhost:5173/api/health/ (or http://localhost:8000/api/health/)

3. **Load clearly labelled SAMPLE data and demo accounts**
   In a second terminal:
   ```bash
   docker compose exec backend python manage.py seed_sample_data
   ```
   Demo mobile numbers (passwords come from `.env`):
   - Applicant 1: `9000000001` (`DEMO_APPLICANT_PASSWORD`)
   - Applicant 2: `9000000002` (`DEMO_APPLICANT2_PASSWORD`)
   - Field Officer: `9000000003` (`DEMO_OFFICER_PASSWORD`)
   - Committee Member: `9000000004` (`DEMO_COMMITTEE_PASSWORD`)
   - System Admin: `9000000005` (`DEMO_ADMIN_PASSWORD`)

## Running Tests & Demo

- **Backend + AI Pytest suites (inside `backend` container):**
  ```bash
  docker compose exec -T backend pytest -v
  docker compose exec -T backend pytest -v /ai/tests
  ```
- **Frontend production build:**
  ```powershell
  cd frontend
  npm.cmd run build
  ```
- **Playwright E2E tests (360×780 mobile viewport against `http://localhost:5173`):**
  ```powershell
  cd frontend
  npm.cmd install
  .\node_modules\.bin\playwright.cmd test
  ```
  *(Uses Microsoft Edge by default on Windows via `playwright.config.js`; set `PLAYWRIGHT_CHANNEL=""` after `npx playwright install chromium` to use downloaded Chromium.)*
- **End-to-end SAMPLE demo script (clean stump proof + flagged case):**
  ```bash
  docker compose exec -T backend python /scripts/demo.py
  ```

## AI Module (`ai/`)

- `ai/validate_dataset.py`: Checks YOLO labels (`tree`, `stump`, `sapling`), image readability, and metadata (`filename, place_group, date, phone, class, permission_by`). If fewer than `--min-per-class` (default `300`) images exist per class, validation fails and **detection remains off**.
- `ai/split_by_place.py`: Splits ~70% train / 15% val / 15% test grouped by `place_group` so photos from one plot never appear in both training and testing.
- `ai/train.py`: Trains `yolo11n.pt` only after validation passes and `ultralytics` is installed, and evaluates per-class precision/recall with error examples.
- `ai/verify.py`: Optional detection helper (`AI_SERVICE_URL` in `.env.example`, blank/off by default). The entire E-Maram app works without the AI service and shows `"stump detection: not checked"`.

## Security, Login Limits, Backup & Restore

- **Login rate limits**: `POST /api/auth/login/` enforces DRF throttling (`10/minute`) plus a 5-failure temporary lockout (`429 Too Many Requests`).
- **Admin screens**: Admin (`9000000005`) can manage users/roles, edit placeholder `Setting` records, and inspect `AuditLog` without gaining case-decision powers.
- **Deployment check**: Run `docker compose exec -T backend python manage.py check --deploy` before any live deployment (`DEBUG=false`, strong `DJANGO_SECRET_KEY`, HTTPS, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`).
- **Backup & Restore (PostgreSQL/PostGIS + private `media_data` volume):**
  - Windows (PowerShell):
    ```powershell
    powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1
    powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 -BackupDir backups\<timestamp>
    ```
  - macOS / Linux:
    ```bash
    ./scripts/backup.sh
    ./scripts/restore.sh backups/<timestamp>
    ```

## Phone Testing (Camera, GPS, and Service Worker)

1. **Android USB Port Forwarding (Recommended)**
   - Enable **USB Debugging** on the Android phone and connect via USB.
   - Run: `adb reverse tcp:5173 tcp:5173`
   - Open `http://localhost:5173` in Chrome on the phone.
2. **Local HTTPS (iOS / Wi-Fi)**
   - Terminate local HTTPS (e.g., `mkcert` + Caddy/Nginx) in front of `http://127.0.0.1:5173`, trust the local CA on the phone, and add the HTTPS origin to `CSRF_TRUSTED_ORIGINS` and `DJANGO_ALLOWED_HOSTS` in `.env`.

## What Is Untested

- **Real YOLO model training & accuracy on Kanniyakumari field photos**: No field dataset of 300+ photos per class (`tree`, `stump`, `sapling`) exists yet; AI detection remains **off** (`"stump detection: not checked"`).
- **Physical Android / iOS hardware testing**: Real phone camera capture, outdoor tree-canopy GPS drift, flight-mode browser close/reopen persistence, and sunlight readability have not been tested on physical mobile devices.
- **Live OpenStreetMap tile loading & SMS gateway integration**: OTP/SMS sending is not wired to a telecom gateway; map tile loading under slow mobile data was not field-tested.
- **Production HTTPS deployment**: `python manage.py check --deploy` reports the expected 6 local-dev warnings (`DEBUG=True`, non-HTTPS cookies/HSTS, local `SECRET_KEY` length) until deployed behind HTTPS with production `.env` secrets.
- **Tamil legal wording review**: `frontend/src/locales/ta.json` has not been reviewed by a native Tamil revenue/forest terminology specialist or tested against confirmed department G.O.s.
