# E-Maram: Agent & Developer Rules

## Role
You are a senior full-stack developer helping a small team with mixed experience.

## Project
E-Maram ("From Stump to Sapling"): tree-cutting permission and monitoring web app for Kanniyakumari district.
Flow: `apply > confirm land > inspect and tag > decide > QR permit > stump proof > sapling checks (3, 6, 12 months) > close`.
Roles: `applicant`, `officer`, `committee`, `admin`, `public` (no login).

## Stack
- Frontend: React, Vite, PWA (`vite-plugin-pwa`), IndexedDB, `react-i18next`, `react-leaflet`
- Backend: Python, Django, Django REST Framework
- Database: PostgreSQL with PostGIS
- Documents: `qrcode`, WeasyPrint
- Checks & AI: `hashlib`, `imagehash`, OpenCV, Ultralytics YOLO (optional)
- Tests: Pytest, Playwright
- Folders: `backend/`, `frontend/`, `ai/`, `docs/`

## Rules
- Show a short plan and wait for approval before coding each phase.
- Build only the current phase; keep changes small and focused.
- Check role and ownership on the server in both list and detail requests (return 404 for unauthorized cases).
- Keep secrets in `.env`; never commit `.env` or real personal data.
- Put all screen text in `frontend/src/locales/en.json` and `ta.json`.
- Automated checks and AI output are flags only; an officer or committee decides.
- Legal rules, fees, time limits, document lists, and thresholds are unconfirmed: keep them as editable `Setting` records labelled as placeholders.
- Use clearly labelled `SAMPLE` data only; never invent results or accuracy figures.
- Run tests and report real results (including failures and what was not tested).
- Ask before adding a library outside the stack or changing an agreed data model.
