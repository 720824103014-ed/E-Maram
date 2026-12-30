# E-Maram Requirements

## Overview
E-Maram ("From Stump to Sapling") is a tree-cutting permission and monitoring web application for Kanniyakumari district.

## Core Workflow
`apply > confirm land > inspect and tag > decide > QR permit > stump proof > sapling checks (3, 6, 12 months) > close`

## Roles
- `applicant`: Creates and submits own applications, views own status, downloads own permit, uploads stump/sapling proof.
- `officer`: Views assigned cases, confirms/changes land category (keeping suggested value + reason), records inspection tags/girth/GPS/photos, reviews flags and sapling checks.
- `committee`: Views assigned inspected cases and evidence, approves/rejects/sends back with mandatory reason, sets replanting conditions.
- `admin`: Manages users and roles, edits placeholder legal/system settings, reviews audit log and reports (cannot decide cases).
- `public` (no login): Verifies QR permit by random token (minimal fields only), submits suspected illegal cutting reports.

## Security & Legal Rules
- All role and ownership checks are enforced on the server for both list and detail endpoints (returning `404` for unauthorized case access).
- Officers and committee members cannot act on their own applications.
- Status transitions are defined in one place on the server inside `transaction.atomic()` with `select_for_update()` and logged in append-only `AuditLog`.
- Legal rules, fees, time limits, document lists, and verification thresholds are unconfirmed and stored as editable `Setting` records labelled as placeholders.
- All timestamps are stored in UTC and displayed in IST (`Asia/Kolkata`).
