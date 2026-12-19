# Milestones

This file is the delivery plan for the first release. It follows `docs/architecture.md`. Each milestone is one branch, one ticket list, and one acceptance bar: a ticket is done only when its checklist passes and CI is green.

Milestone 1 is complete. Milestone 2 (WhatsApp messaging core) is in progress. This document does not change that work.

## Overview

| Milestone | Name | Branch | Status | Estimated hours |
| --- | --- | --- | --- | --- |
| M1 | Project setup | `milestone/1-setup` | Complete | 20 |
| M2 | WhatsApp messaging core | `milestone/2-messaging` | In progress | 36 |
| M3 | Auth, roles, audit | `milestone/3-auth` | Not started | 51 |
| M4 | Students | `milestone/4-students` | Not started | 43 |
| M5 | Notices and homework | `milestone/5-notices` | Not started | 34 |
| M6 | Attendance | `milestone/6-attendance` | Not started | 27 |
| M7 | Exams and results | `milestone/7-exams` | Not started | 40 |
| M8 | Fees | `milestone/8-fees` | Not started | 40 |
| M9 | Admission Assistant | `milestone/9-admissions` | Not started | 60 |
| M10 | Hardening, deployment, pilot | `milestone/10-launch` | Not started | 71 |
| | **Total** | | | **422** |

Hours are engineering estimates for one developer who already knows the stack. M10-T9 also needs two calendar weeks of classroom use.

## Rules for every milestone

- One branch per milestone, named `milestone/N-name`.
- One commit per ticket. The commit message starts with the ticket id, for example `M3-T2: ...`.
- A ticket is done only when its acceptance criteria pass and CI is green.
- Every parent-visible or financial write inserts an audit row in the same transaction.
- Tenancy rules and composite foreign keys from architecture section 9 apply to every tenant table and every child reference.
- No code outside `modules/messaging/providers` may call WhatsApp. Domain modules enqueue through the messaging service.
- When all tickets of a milestone pass, push the milestone branch, then open a pull request with base `main` and compare the milestone branch. Use the GitHub CLI (`gh pr create --base main`) if it is installed and logged in; otherwise give the exact link to open the pull request.
- PR title: `Milestone N: <name>`. PR description: the ticket list with pass or fail for each acceptance criterion, and the test commands.
- Never merge the pull request and never delete the branch. Merge and delete happen on GitHub.
- After opening the PR, wait for the GitHub Actions checks and report each check's result. If a check fails, fix it on the same branch with a new commit, push, and report again.
- Do not start the next milestone until the pull request is confirmed merged.

Shared implementation rules that follow from those invariants:

- Tenant comes from the authenticated token. A client-supplied school id is ignored. A row that belongs to another school returns `not_found`.
- Role checks live in services. Hiding a button is not access control. In-tenant unauthorized access returns `forbidden`.
- Lists use `limit` (default 50, max 100) and `offset`. Errors use `error.code`, `error.message`, and `error.request_id`.
- Logs may include `school_id`, `user_id`, and the last four digits of a phone number. Logs omit message bodies, tokens, passwords, dates of birth, and scores.
- CI uses the fake WhatsApp provider and never calls Meta.

## Milestone 3 — Auth, roles, audit

Branch: `milestone/3-auth`  
Depends on: M1, M2  
Estimated hours: 51

Staff sign-in, school context, role checks, audit writes, and the admin messaging screens deferred from M2.

### M3-T1 — Migrations for users, refresh tokens, and audit logs

**What to build.** Alembic upgrade and downgrade for `users`, `refresh_tokens`, and `audit_logs` exactly as in section 9.3, including `UNIQUE (school_id, id)` on `users`, composite FK `(school_id, user_id)` from `refresh_tokens` to `users`, citext email, and the listed indexes. Create or document the application database role so it may `INSERT` and `SELECT` on `audit_logs` and may not `UPDATE` or `DELETE` those rows. Alembic keeps using a separate migration role.

**Acceptance criteria**

- [ ] Upgrade on a database at the M2 head creates the three tables with the section 9.3 columns, checks, unique constraints, and indexes.
- [ ] `refresh_tokens` rejects a `user_id` whose `school_id` does not match.
- [ ] Downgrade removes the three tables and leaves M2 tables intact.
- [ ] The application role can insert and select `audit_logs` and cannot update or delete them.
- [ ] CI migration check stays green.

**Architecture sections.** 3 (invariants 1, 2, 9), 9.1, 9.3 (`users`, `refresh_tokens`, `audit_logs`), 13, 17.

**Estimate.** 4 hours.

### M3-T2 — Password hashing, JWT cookies, and auth endpoints

**What to build.** Argon2id password hashing. Access and refresh JWTs stored as HTTP-only cookies. `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh` with rotation, `POST /api/v1/auth/logout`, and `GET /api/v1/auth/me`. Access tokens last 15 minutes. Refresh tokens last 14 days, are stored only as a hash, and rotate on refresh. Login is rate-limited per IP and per email. Redis holds the counters.

**Acceptance criteria**

- [ ] Login with a valid email and password sets access and refresh cookies and returns the current user, role, and school.
- [ ] Login with a bad password returns `unauthorized` and does not set cookies.
- [ ] Refresh rotates the refresh token; the previous refresh token cannot be used again.
- [ ] Logout revokes the refresh token.
- [ ] `GET /me` returns the signed-in user and rejects a missing or expired access cookie.
- [ ] Repeated login failures from one IP or one email return `rate_limited`.
- [ ] Passwords and tokens are absent from logs.

**Architecture sections.** 2, 3 (D10), 8 (D10), 11 (Auth), 11 (rate limits), 13, 14.

**Estimate.** 8 hours.

### M3-T3 — CSRF, cookie flags, school context, and suspended schools

**What to build.** Cookie-authenticated mutations require a CSRF header that the UI reads from a non-HTTP-only CSRF cookie. Cookies are `Secure`, `HttpOnly` where required, and `SameSite=Lax`. Request school context comes from the token, not the URL or body. A row that belongs to another school returns `not_found`. A suspended school rejects staff API calls.

**Acceptance criteria**

- [ ] A mutation without a matching CSRF header is rejected.
- [ ] Access and refresh cookies are `HttpOnly` and `SameSite=Lax`; the CSRF cookie is readable by the UI.
- [ ] Handlers ignore a client-supplied school id that disagrees with the token.
- [ ] Cross-tenant reads and writes return the same `not_found` response as a missing id.
- [ ] Staff API calls for a suspended school are rejected.

**Architecture sections.** 3 (invariants 1, D3, D10), 8 (D3, D10), 10, 11, 13.

**Estimate.** 5 hours.

### M3-T4 — Permission framework

**What to build.** Service-level role checks for admin, teacher, and accountant. A helper for teacher assignment scope: a teacher is in scope for a section when a `teacher_assignments` row exists, and for marks when the assignment covers that subject. Cross-school access remains `not_found`. In-school role or assignment failure is `forbidden`.

**Acceptance criteria**

- [ ] Each protected use case checks the role in the service, not only in the UI.
- [ ] The teacher-scope helper answers section scope and subject scope.
- [ ] Admin is not limited to assignment rows.
- [ ] Accountant has no section scope.
- [ ] Unit tests cover allow and deny decisions for the three roles.

**Architecture sections.** 3 (invariant 8), 6, 9.3 (`teacher_assignments`), 10, 17.

**Estimate.** 4 hours.

### M3-T5 — Users API

**What to build.** Admin-only `POST /api/v1/users`, `GET /api/v1/users`, and `PATCH /api/v1/users/{user_id}`. Body may include `staff_phone_e164` and `alert_on_admission`. `alert_on_admission` true requires `staff_phone_e164`. Deactivation revokes refresh tokens. Writes insert an audit row in the same transaction.

**Acceptance criteria**

- [ ] Only an admin in the same school can create, list, or patch users.
- [ ] Teacher and accountant receive `forbidden`.
- [ ] A user id from another school returns `not_found`.
- [ ] `alert_on_admission` true without `staff_phone_e164` is rejected.
- [ ] Deactivation sets `is_active` false and revokes that user’s refresh tokens.
- [ ] Create and patch write an audit row in the same transaction.

**Architecture sections.** 9.3 (`users`), 10, 11 (Auth), 13.

**Estimate.** 5 hours.

### M3-T6 — Audit log service and read API

**What to build.** An audit service that inserts `audit_logs` in the same transaction as the business write. `metadata` stores ids and changed field names, never passwords, tokens, or full message bodies. `GET /api/v1/audit-logs` is admin-only and lists the current school’s rows.

**Acceptance criteria**

- [ ] A rolled-back business write leaves no audit row.
- [ ] A committed parent-visible or financial write has a matching audit row.
- [ ] `metadata` contains no passwords, tokens, or full message bodies.
- [ ] Admin can list audit logs for the current school.
- [ ] Teacher and accountant receive `forbidden`.
- [ ] The application role still cannot update or delete audit rows.

**Architecture sections.** 3 (invariant 9), 9.3 (`audit_logs`), 10, 11 (Operations), 13.

**Estimate.** 4 hours.

### M3-T7 — Admin APIs for message templates and the message log

**What to build.** The messaging staff APIs deferred from M2: `GET` and `POST /api/v1/message-templates`, and `GET /api/v1/messages` with filters `source_module`, `source_id`, and `status`. Admin only. There is no `POST /api/v1/messages`. Registering a template stores an already approved name and intent. Writes insert an audit row.

**Acceptance criteria**

- [ ] Admin can list and register approved templates for the current school.
- [ ] Admin can list outbound messages with the documented filters.
- [ ] Teacher and accountant receive `forbidden` on template registration and the full message log.
- [ ] A template or message row from another school returns `not_found`.
- [ ] No staff endpoint accepts a raw WhatsApp payload.
- [ ] Template registration writes an audit row in the same transaction.

**Architecture sections.** 3 (invariants 3, 7), 9.3 (`message_templates`, `outbound_messages`), 10, 11 (Messaging), 12.3, 13.

**Estimate.** 4 hours.

### M3-T8 — Bootstrap command for the first school and admin

**What to build.** A one-shot command that creates the first school and its admin against an empty database. The API does not create a default admin on startup.

**Acceptance criteria**

- [ ] The command creates one school and one admin with an Argon2id password hash.
- [ ] A second run against a database that already has a school fails without inserting another admin.
- [ ] The created admin can sign in through `POST /api/v1/auth/login`.
- [ ] Startup of the API does not insert a default admin.

**Architecture sections.** 11, 15.

**Estimate.** 3 hours.

### M3-T9 — Web login, auth guard, layout, logout, and users page

**What to build.** Working staff login, an auth guard on staff routes, a layout shell, logout, and an admin users page that can set role, `staff_phone_e164`, and `alert_on_admission`. The UI reads the CSRF cookie and sends the CSRF header on mutations. Tokens stay in HTTP-only cookies, not `localStorage`.

**Acceptance criteria**

- [ ] A signed-out visitor is sent to login.
- [ ] Login lands in the staff layout; logout clears the session.
- [ ] `/login` is no longer a placeholder.
- [ ] Admin can list users and create or update a user, including the staff phone and admission-alert flag.
- [ ] Teacher and accountant cannot open the users page as a write surface.
- [ ] Browser verification covers login, guard, logout, and the users page.

**Architecture sections.** 2, 7, 8 (D10), 10, 11, 13.

**Estimate.** 8 hours.

### M3-T10 — Auth, CSRF, tenancy, and permission tests

**What to build.** Automated tests for token rotation, CSRF, cross-tenant access, and the section 10 permission-matrix rows that exist after M3: manage users, view audit log, register WhatsApp templates, and view the message log.

**Acceptance criteria**

- [ ] Refresh rotation invalidates the previous refresh token.
- [ ] A mutation without CSRF is rejected.
- [ ] Cross-tenant access returns `not_found`.
- [ ] One parameterized test covers each M3 permission-matrix row for admin, teacher, and accountant.
- [ ] CI is green.

**Architecture sections.** 10, 11, 13, 17.

**Estimate.** 6 hours.

## Milestone 4 — Students

Branch: `milestone/4-students`  
Depends on: M3  
Estimated hours: 43

Student records, guardians, sections, subjects, enrollments, teacher assignments, and admin Excel or CSV import.

### M4-T1 — Migrations for students, sections, and assignments

**What to build.** Alembic upgrade and downgrade for `subjects`, `sections`, `students`, `guardians`, `enrollments`, and `teacher_assignments` as in section 9.3, with composite tenant foreign keys, unique constraints, and indexes.

**Acceptance criteria**

- [ ] Upgrade creates the six tables with section 9.3 columns, checks, unique constraints, and indexes.
- [ ] A guardian, enrollment, or assignment cannot reference a parent row from another school.
- [ ] Partial unique indexes enforce one primary guardian per student and one open enrollment per student.
- [ ] Downgrade removes the six tables and leaves M3 tables intact.

**Architecture sections.** 3 (invariants 1, 2), 9.1, 9.3, 17.

**Estimate.** 5 hours.

### M4-T2 — Students and guardians API

**What to build.** `GET`/`POST /api/v1/students`, `GET`/`PATCH /api/v1/students/{student_id}`, `GET`/`POST /api/v1/students/{student_id}/guardians`, and `PATCH /api/v1/guardians/{guardian_id}`. GET follows section 11: admin, accountant, and assigned teacher. POST and PATCH of students and guardians are admin-only. Teacher GET is limited to assigned sections. Writes insert an audit row. Collecting a guardian phone at enrollment sets `whatsapp_opt_in_at` when the school has collected consent.

**Acceptance criteria**

- [ ] Admin can create and edit students and guardians in the current school.
- [ ] Accountant can view students and guardians and cannot write them.
- [ ] Teacher can view students in assigned sections and cannot view unassigned sections.
- [ ] Cross-tenant ids return `not_found`.
- [ ] Phone numbers are stored as E.164.
- [ ] Writes insert an audit row in the same transaction.

**Architecture sections.** 9.3 (`students`, `guardians`), 10, 11 (Students), 12.3, 13.

**Estimate.** 6 hours.

### M4-T3 — Sections, subjects, enrollments, and teacher assignments API

**What to build.** Section, subject, enrollment, and teacher-assignment endpoints from section 11. GET sections and subjects is available to staff. Writes are admin-only. `GET /api/v1/sections/{section_id}/students` is admin, accountant, or assigned teacher. The assigned user on a teacher assignment must have role `teacher`.

**Acceptance criteria**

- [ ] Admin can create and patch sections and subjects, enroll a student, and create or delete a teacher assignment.
- [ ] Teacher and accountant cannot manage sections, subjects, enrollments, or assignments.
- [ ] A teacher assignment for a non-teacher user is rejected.
- [ ] Assignment FKs use `(school_id, user_id)`, `(school_id, section_id)`, and `(school_id, subject_id)`.
- [ ] Cross-tenant ids return `not_found`.
- [ ] Writes insert an audit row in the same transaction.

**Architecture sections.** 9.3 (`subjects`, `sections`, `enrollments`, `teacher_assignments`), 10, 11 (Students).

**Estimate.** 6 hours.

### M4-T4 — Student import

**What to build.** `POST /api/v1/students/import` for `.xlsx` and `.csv`. Required and optional columns, validation report, `dry_run`, idempotent upsert on `(school_id, admission_no)`, and an audit row, as specified in section 11.

**Acceptance criteria**

- [ ] Admin-only. Teacher and accountant receive `forbidden`.
- [ ] The report includes accepted count, rejected count, and one error list per rejected row.
- [ ] `dry_run=true` writes no students, guardians, or enrollments.
- [ ] A commit run inserts a new admission number and updates an existing one.
- [ ] A second run of the same file does not insert a duplicate student.
- [ ] Valid rows commit when `dry_run` is false; rejected rows stay in the report.
- [ ] The import writes an audit row.

**Architecture sections.** 10, 11 (Students import), 17.

**Estimate.** 8 hours.

### M4-T5 — Web students, sections, and assignments

**What to build.** Staff screens for the students list and detail, sections, and teacher assignments, using the M4 APIs and the existing layout shell.

**Acceptance criteria**

- [ ] Admin can open the students list and a student detail, including guardians.
- [ ] Admin can manage sections and assignments from the UI.
- [ ] Teacher sees assigned-section students and does not get admin write controls.
- [ ] Accountant can view students and cannot edit them.
- [ ] Browser verification covers list, detail, sections, and assignments.

**Architecture sections.** 7, 10, 11 (Students).

**Estimate.** 8 hours.

### M4-T6 — Web import page

**What to build.** An admin import page that uploads Excel or CSV, shows the dry-run report, and commits only after the admin confirms.

**Acceptance criteria**

- [ ] Admin can upload `.xlsx` or `.csv`.
- [ ] The dry-run report is shown before any commit.
- [ ] Commit uses the same file and shows accepted and rejected rows.
- [ ] Teacher and accountant cannot open the import page as a write surface.
- [ ] Browser verification covers dry-run then commit.

**Architecture sections.** 10, 11 (Students import), 17.

**Estimate.** 4 hours.

### M4-T7 — Students tests

**What to build.** Tests for composite foreign-key rejection, teacher scope, import idempotency, and the section 10 rows for students, import, sections, subjects, enrollments, and assignments.

**Acceptance criteria**

- [ ] A mismatched `school_id` on a composite FK is rejected by the database.
- [ ] Teacher scope allows assigned sections and denies others.
- [ ] Import dry-run, validation report, and idempotent re-run are covered.
- [ ] Permission-matrix rows for this milestone are parameterized across the three roles.
- [ ] CI is green.

**Architecture sections.** 9, 10, 11, 17.

**Estimate.** 6 hours.

## Milestone 5 — Notices and homework

Branch: `milestone/5-notices`  
Depends on: M2, M4  
Estimated hours: 34

Draft and send notices, including homework as `notice_type = homework`. One outbound row per primary guardian.

### M5-T1 — Migrations for notices and audiences

**What to build.** Alembic upgrade and downgrade for `notices` and `notice_audiences`, including composite FK `(school_id, created_by)` to `users`, audience CHECK rules, and the listed indexes.

**Acceptance criteria**

- [ ] Upgrade creates both tables with section 9.3 columns, checks, and indexes.
- [ ] `created_by` cannot reference a user from another school.
- [ ] Audience rows match `audience_scope`: section id, student id, or both null for a whole-school notice.
- [ ] Downgrade removes both tables and leaves earlier tables intact.

**Architecture sections.** 9.1, 9.3 (`notices`, `notice_audiences`), 17.

**Estimate.** 3 hours.

### M5-T2 — Notices API

**What to build.** `POST`/`GET /api/v1/notices` and `GET /api/v1/notices/{notice_id}`. Create a draft with `notice_type` `general` or `homework`. Teachers may only target assigned sections. Teachers see notices they created. Admin can create a school-wide notice.

**Acceptance criteria**

- [ ] Admin and teacher can create a draft; accountant cannot.
- [ ] Teacher cannot create a school-wide notice or target an unassigned section.
- [ ] Teacher list returns only notices they created.
- [ ] Optional filter `notice_type` works.
- [ ] Cross-tenant ids return `not_found`.
- [ ] Create writes an audit row in the same transaction.

**Architecture sections.** 9.3 (`notices`), 10, 11 (Notices).

**Estimate.** 5 hours.

### M5-T3 — Audience expansion to primary guardians

**What to build.** Expand a notice audience to primary guardians. One notice to one guardian is one outbound recipient even if that guardian has two children in the audience. The body names the children.

**Acceptance criteria**

- [ ] School, section, and student audiences resolve to primary guardians.
- [ ] A guardian with two children in the audience produces one recipient, and the body names both children.
- [ ] Students without a primary guardian are omitted from the send set and reported to the caller.
- [ ] Expansion stays inside the current school.

**Architecture sections.** 9.3 (`guardians`, `outbound_messages`), 11 (Notices), 12.1.

**Estimate.** 5 hours.

### M5-T4 — Send endpoint

**What to build.** `POST /api/v1/notices/{notice_id}/send`. Expand primary guardians, insert outbound rows through messaging in the same transaction, use idempotency key `notice:{notice_id}:to:{e164}`, write an audit row, and enqueue Celery after commit. A second call returns the current notice. Homework uses intent `homework`; a general notice uses intent `notice`. Callers cannot choose session text or a template.

**Acceptance criteria**

- [ ] Send is allowed for admin or the notice creator.
- [ ] Outbound rows and the audit row commit with the notice status change.
- [ ] Each guardian gets one row with the documented idempotency key.
- [ ] A second send returns the current notice and does not insert a second row per guardian.
- [ ] Celery is notified only after commit.
- [ ] Notices do not import the WhatsApp provider.

**Architecture sections.** 3 (invariants 3, 6, 7), 8 (D6), 11 (Notices), 12.1, 12.3, 12.4.

**Estimate.** 5 hours.

### M5-T5 — Delivery endpoint

**What to build.** `GET /api/v1/notices/{notice_id}/delivery` returns counts by outbound status. Admin or the notice creator. Teachers see delivery counts for their notices, not the full messaging log.

**Acceptance criteria**

- [ ] The response counts `queued`, `sending`, `retry_wait`, `sent`, `delivered`, `read`, `failed`, and `cancelled`.
- [ ] Admin or the creator can read delivery; another teacher cannot.
- [ ] Accountant cannot read notice delivery except where section 10 allows fee-reminder delivery, which is out of scope here.
- [ ] Cross-tenant ids return `not_found`.

**Architecture sections.** 10, 11 (Notices), 12.4, 13.

**Estimate.** 3 hours.

### M5-T6 — Web compose, send, and delivery

**What to build.** Screens to compose a general notice or homework notice, pick the audience, send, and view delivery counts.

**Acceptance criteria**

- [ ] Admin can compose a school-wide notice or homework notice.
- [ ] Teacher can compose only for assigned sections.
- [ ] Send shows the notice as queued or completed according to the API.
- [ ] Delivery view shows counts by outbound status.
- [ ] Browser verification covers compose, send, and delivery for a general notice and a homework notice.

**Architecture sections.** 7, 10, 11 (Notices), 12.4.

**Estimate.** 8 hours.

### M5-T7 — Notices tests

**What to build.** Tests that a teacher cannot target an unassigned section, a duplicate guardian gets one row, and the section 10 notice permission-matrix rows hold.

**Acceptance criteria**

- [ ] Teacher send or create against an unassigned section returns `forbidden`.
- [ ] Two children with the same primary guardian produce one outbound row.
- [ ] Permission-matrix rows for school-wide notices, section notices, homework notices, and delivery views are covered.
- [ ] CI is green.

**Architecture sections.** 10, 11, 17.

**Estimate.** 5 hours.

## Milestone 6 — Attendance

Branch: `milestone/6-attendance`  
Depends on: M4, M5  
Estimated hours: 27

Section sessions, marks, student history, and optional absence alerts.

### M6-T1 — Migrations for attendance sessions and marks

**What to build.** Alembic upgrade and downgrade for `attendance_sessions` and `attendance_marks`, including composite FK `(school_id, taken_by)` to `users`, unique `(school_id, section_id, session_date)`, and unique `(school_id, session_id, student_id)`.

**Acceptance criteria**

- [ ] Upgrade creates both tables with section 9.3 columns, checks, and indexes.
- [ ] `taken_by` cannot reference a user from another school.
- [ ] A second session for the same school, section, and date is rejected.
- [ ] Downgrade removes both tables and leaves earlier tables intact.

**Architecture sections.** 9.1, 9.3 (`attendance_sessions`, `attendance_marks`), 17.

**Estimate.** 3 hours.

### M6-T2 — Sessions API, marks, filters, and student history

**What to build.** `POST`/`GET /api/v1/attendance/sessions`, `PUT /api/v1/attendance/sessions/{session_id}/marks`, and `GET /api/v1/students/{student_id}/attendance`. POST body includes section, date, and marks. GET filters: `section_id`, `session_date`. Admin and assigned teacher only.

**Acceptance criteria**

- [ ] Admin and assigned teacher can create a session with marks.
- [ ] A duplicate section and date returns `conflict`.
- [ ] List filters by `section_id` and `session_date`.
- [ ] Marks can be replaced through PUT.
- [ ] Student history returns that student’s marks.
- [ ] Accountant receives `forbidden`.
- [ ] Writes insert an audit row in the same transaction.

**Architecture sections.** 9.3, 10, 11 (Attendance).

**Estimate.** 6 hours.

### M6-T3 — Enrollment and teacher-scope rules

**What to build.** Service rules: the student must have an open enrollment in the session’s section, and a teacher may take or view attendance only for assigned sections.

**Acceptance criteria**

- [ ] A mark for a student without an open enrollment in that section is rejected.
- [ ] Teacher access to an unassigned section returns `forbidden`.
- [ ] Admin is not limited to assignments.
- [ ] Cross-tenant session or student ids return `not_found`.

**Architecture sections.** 3 (invariant 8), 9.3 (`attendance_marks`, `enrollments`), 10.

**Estimate.** 3 hours.

### M6-T4 — Notify absences

**What to build.** `POST /api/v1/attendance/sessions/{session_id}/notify-absences`. Enqueue one outbound per absent student to the primary guardian, intent `attendance_absent`, idempotency key `attendance:{session_id}:student:{student_id}:absent`. Insert outbound rows in the same transaction and enqueue after commit.

**Acceptance criteria**

- [ ] Admin and assigned teacher can notify; accountant cannot.
- [ ] Only `absent` marks produce outbound rows.
- [ ] A second call does not insert a second row for the same student.
- [ ] Messaging chooses session text or template; the attendance module does not.
- [ ] The write inserts an audit row in the same transaction.

**Architecture sections.** 10, 11 (Attendance), 12.1, 12.3.

**Estimate.** 4 hours.

### M6-T5 — Web take attendance and history

**What to build.** A take-attendance screen and a history view for a section or student.

**Acceptance criteria**

- [ ] Admin and assigned teacher can open a section, mark students, and save.
- [ ] History shows past sessions and a student’s marks.
- [ ] Accountant cannot open the take-attendance screen.
- [ ] Browser verification covers taking attendance and opening history.

**Architecture sections.** 7, 10, 11 (Attendance), 17.

**Estimate.** 6 hours.

### M6-T6 — Attendance tests

**What to build.** Tests for unique session date, open-enrollment rule, teacher scope, absence-alert idempotency, and the section 10 attendance permission-matrix rows.

**Acceptance criteria**

- [ ] Duplicate section and date is rejected.
- [ ] A student without an open enrollment cannot be marked.
- [ ] Teacher scope is enforced on take, view, and notify.
- [ ] Notify-absences is idempotent.
- [ ] Permission-matrix rows for take, view, and send absence alert are covered.
- [ ] CI is green.

**Architecture sections.** 10, 11, 17.

**Estimate.** 5 hours.

## Milestone 7 — Exams and results

Branch: `milestone/7-exams`  
Depends on: M4, M5  
Estimated hours: 40

Exams, exam subjects with date and syllabus, scores, publication, reminders, and parent result messages.

### M7-T1 — Migrations for exams, subjects, scores, and publications

**What to build.** Alembic upgrade and downgrade for `exams`, `exam_subjects` (including `exam_date` and `syllabus`), `scores`, and `result_publications`, with composite FKs including `(school_id, entered_by)` and `(school_id, published_by)` to `users`.

**Acceptance criteria**

- [ ] Upgrade creates the four tables with section 9.3 columns, checks, and indexes.
- [ ] `entered_by` and `published_by` cannot reference a user from another school.
- [ ] Partial unique index allows only one active publication per exam.
- [ ] Downgrade removes the four tables and leaves earlier tables intact.

**Architecture sections.** 9.1, 9.3, 17.

**Estimate.** 4 hours.

### M7-T2 — Exams and exam subjects API

**What to build.** `GET`/`POST /api/v1/exams`, `GET`/`PATCH /api/v1/exams/{exam_id}`, `POST /api/v1/exams/{exam_id}/subjects`, and `PATCH /api/v1/exams/{exam_id}/subjects/{exam_subject_id}`. Subject body includes `subject_id`, `max_marks`, optional `exam_date`, and optional `syllabus`. PATCH updates `max_marks`, `exam_date`, or `syllabus`.

**Acceptance criteria**

- [ ] Admin can create and patch exams and exam subjects.
- [ ] Assigned teacher can GET exams; accountant cannot manage exams.
- [ ] PATCH can set or clear `exam_date` and `syllabus`.
- [ ] Cross-tenant ids return `not_found`.
- [ ] Writes insert an audit row in the same transaction.

**Architecture sections.** 9.3 (`exams`, `exam_subjects`), 10, 11 (Exams and results).

**Estimate.** 5 hours.

### M7-T3 — Scores API

**What to build.** `PUT`/`GET /api/v1/exams/{exam_id}/scores`. `marks <= max_marks` is enforced in the exams service. Teacher must be assigned to that subject. Score writes are rejected while a result publication is active.

**Acceptance criteria**

- [ ] Admin and the teacher assigned to the subject can enter marks.
- [ ] Marks above `max_marks` are rejected.
- [ ] A teacher not assigned to the subject receives `forbidden`.
- [ ] Writes are rejected while the exam is published, until an admin unpublishes.
- [ ] Writes insert an audit row in the same transaction.

**Architecture sections.** 9.3 (`scores`, `exam_subjects`, `result_publications`), 10, 11.

**Estimate.** 5 hours.

### M7-T4 — Publish, unpublish, and student results

**What to build.** `POST /api/v1/exams/{exam_id}/publish`, `POST /api/v1/exams/{exam_id}/unpublish`, and `GET /api/v1/students/{student_id}/results`. Publish and unpublish are admin-only. Results GET is admin or a teacher assigned to the student’s section.

**Acceptance criteria**

- [ ] Admin can publish and unpublish.
- [ ] Teacher and accountant cannot publish or unpublish.
- [ ] Student results are visible to admin and the assigned section teacher.
- [ ] Publish and unpublish write an audit row in the same transaction.
- [ ] Cross-tenant ids return `not_found`.

**Architecture sections.** 9.3 (`result_publications`), 10, 11.

**Estimate.** 4 hours.

### M7-T5 — Exam date reminder Beat job

**What to build.** Beat job every hour at minute 10. Acts for a school when the local hour is 08:00. Selects `exam_subjects` whose `exam_date` is tomorrow and enqueues one reminder per active enrolled student in that exam’s academic year, to the primary guardian. The reminder lists subject name, `exam_date`, and `syllabus`. When `syllabus` is null, the reminder states that the syllabus is not listed. Idempotency key `exam-subject:{exam_subject_id}:date-reminder:{exam_date}:student:{student_id}:to:{e164}`. Intent `exam_reminder`.

**Acceptance criteria**

- [ ] The job acts only when the school-local hour is 08:00.
- [ ] A reminder is sent only when `exam_date` is set and is tomorrow.
- [ ] The body includes subject, date, and syllabus, or states that the syllabus is not listed.
- [ ] A second run on the same day does not create a second outbound row.
- [ ] Missing opt-in or a missing approved template fails that outbound row and does not fall back to session text.

**Architecture sections.** 8 (D14), 9.3 (`exam_subjects`), 12.3, 12.7.

**Estimate.** 4 hours.

### M7-T6 — Notify parents of results

**What to build.** `POST /api/v1/exams/{exam_id}/notify-parents`, admin only, allowed only while published. Enqueue one `result_published` message per student who has scores, to the primary guardian. The parent message contains the fields in section 12.8, including marks. Idempotency key `result:{exam_id}:student:{student_id}:to:{e164}`.

**Acceptance criteria**

- [ ] Notify is rejected when the exam is not published.
- [ ] Each scored student produces one outbound row to the primary guardian.
- [ ] The body includes school name, student full name, exam name, academic year, subject marks and max marks, totals, and the publication date in the school timezone.
- [ ] A subject with no score row is omitted. Other students’ marks, rank, and class average are omitted.
- [ ] Application logs omit scores.
- [ ] The write inserts an audit row in the same transaction.

**Architecture sections.** 10, 11, 12.3, 12.8, 13.

**Estimate.** 4 hours.

### M7-T7 — Web exams, marks grid, publish, and notify

**What to build.** Screens for exams, exam subjects, a marks entry grid, publish, unpublish, and notify parents.

**Acceptance criteria**

- [ ] Admin can create an exam, add subjects with date and syllabus, publish, and notify.
- [ ] Assigned teacher can enter marks for the assigned subject.
- [ ] Marks entry is blocked in the UI while published; the API remains the authority.
- [ ] Browser verification covers marks entry, publish, and notify.

**Architecture sections.** 7, 10, 11, 12.8.

**Estimate.** 8 hours.

### M7-T8 — Exams and results tests

**What to build.** Tests for max marks, teacher subject scope, publish lock, reminder content, result message fields, composite FK rejection for `entered_by`, and the section 10 exam and result permission-matrix rows.

**Acceptance criteria**

- [ ] Marks above max are rejected.
- [ ] Unassigned teacher cannot enter marks.
- [ ] Score writes fail while published.
- [ ] Exam date reminders include subject, date, and syllabus.
- [ ] Result notify includes marks in the parent message.
- [ ] Permission-matrix rows for exams, publish, view results, and notify parents are covered.
- [ ] CI is green.

**Architecture sections.** 10, 11, 12.7, 12.8, 17.

**Estimate.** 6 hours.

## Milestone 8 — Fees

Branch: `milestone/8-fees`  
Depends on: M4, M5  
Estimated hours: 40

Fee plans, invoices, manual payments, and the four reminder stages.

### M8-T1 — Migrations for fee plans, invoices, and payments

**What to build.** Alembic upgrade and downgrade for `fee_plans`, `fee_plan_items`, `invoices` (including `reminders_sent`), and `payments`, with composite FK `(school_id, received_by)` to `users`.

**Acceptance criteria**

- [ ] Upgrade creates the four tables with section 9.3 columns, checks, and indexes.
- [ ] `reminders_sent` is constrained to `0..4`.
- [ ] `received_by` cannot reference a user from another school.
- [ ] Downgrade removes the four tables and leaves earlier tables intact.

**Architecture sections.** 9.1, 9.3, 17.

**Estimate.** 4 hours.

### M8-T2 — Fee plans and items API

**What to build.** `GET`/`POST /api/v1/fee-plans` and `POST /api/v1/fee-plans/{fee_plan_id}/items`. Admin and accountant.

**Acceptance criteria**

- [ ] Admin and accountant can create plans and items.
- [ ] Teacher receives `forbidden`.
- [ ] Item amount must be greater than 0.
- [ ] Cross-tenant ids return `not_found`.
- [ ] Writes insert an audit row in the same transaction.

**Architecture sections.** 9.3 (`fee_plans`, `fee_plan_items`), 10, 11 (Fees).

**Estimate.** 4 hours.

### M8-T3 — Invoice generation

**What to build.** `POST /api/v1/invoices` generates invoices for a section or a student list. `GET /api/v1/invoices` and `GET /api/v1/invoices/{invoice_id}`. Admin and accountant. Invoice total comes from the plan items. Status starts as `issued`, balance equals total, `reminders_sent` starts at 0.

**Acceptance criteria**

- [ ] Admin and accountant can generate invoices for a section or a student list.
- [ ] Teacher receives `forbidden`.
- [ ] Each invoice stores total, balance, due date, and `reminders_sent = 0`.
- [ ] Cross-tenant ids return `not_found`.
- [ ] Generation writes an audit row in the same transaction.

**Architecture sections.** 9.3 (`invoices`), 10, 11 (Fees).

**Estimate.** 5 hours.

### M8-T4 — Payments and void

**What to build.** `POST /api/v1/invoices/{invoice_id}/payments` and `POST /api/v1/invoices/{invoice_id}/void`. Balance updates in the same transaction as the payment. A payment that would make the sum of payments exceed `invoices.total` is rejected. Void is allowed only when no payment rows exist. Status moves among `issued`, `partial`, `paid`, and `void` as the architecture describes.

**Acceptance criteria**

- [ ] Admin and accountant can record a cash, bank, or other payment.
- [ ] Balance and status update in the same transaction as the payment.
- [ ] Overpayment is rejected.
- [ ] Void succeeds only when no payment exists.
- [ ] Teacher receives `forbidden`.
- [ ] Payment and void write an audit row in the same transaction.

**Architecture sections.** 8 (D13), 9.3 (`invoices`, `payments`), 10, 11 (Fees).

**Estimate.** 5 hours.

### M8-T5 — Fee due reminder Beat job

**What to build.** Beat job every hour at minute 5. Acts for a school when the local hour is 08:00. Selects invoices in `issued` or `partial` with `reminders_sent < 4` whose reminder date in the school timezone is today. Stages: `due_minus_3`, `due`, `due_plus_3`, `due_plus_7`. A stage is sent only on its calendar date. A missed stage is not sent later. One reminder per primary guardian. Increment `reminders_sent` in the same transaction as the outbound insert. Idempotency key `invoice:{invoice_id}:reminder:{reminder_stage}`. Intent `fee_due`.

**Acceptance criteria**

- [ ] The job acts only when the school-local hour is 08:00.
- [ ] Each of the four stages sends only on its calendar date.
- [ ] A missed stage is not sent later.
- [ ] An invoice receives at most four reminders.
- [ ] A paid or void invoice receives no further reminders.
- [ ] A unique-key conflict does not increment `reminders_sent` a second time.
- [ ] A second run on the same day does not create a second outbound row.

**Architecture sections.** 8 (D14), 9.3 (`invoices`), 12.3, 12.7.

**Estimate.** 5 hours.

### M8-T6 — Manual remind endpoint

**What to build.** `POST /api/v1/invoices/{invoice_id}/remind`. Same `reminder_stage` idempotency key as the Beat job for the stage whose date is today in the school timezone. Rejected when the invoice is `paid` or `void`, when `reminders_sent` is already 4, or when today is not one of the four reminder dates.

**Acceptance criteria**

- [ ] Admin and accountant can remind; teacher cannot.
- [ ] The manual call and the Beat job for the same stage send once.
- [ ] Paid, void, four-reminder, and wrong-date requests are rejected.
- [ ] The write inserts an audit row in the same transaction.

**Architecture sections.** 10, 11 (Fees), 12.7.

**Estimate.** 3 hours.

### M8-T7 — Web fee plans, invoices, payments, and reminders

**What to build.** Screens for fee plans, invoices, recording a payment, void, and reminders.

**Acceptance criteria**

- [ ] Admin and accountant can manage plans and invoices.
- [ ] A payment can be recorded and the balance updates.
- [ ] Void is available only when no payment exists.
- [ ] Teacher cannot open fee write screens.
- [ ] Browser verification covers plan create, invoice generate, payment, and reminder.

**Architecture sections.** 7, 10, 11 (Fees), 17.

**Estimate.** 8 hours.

### M8-T8 — Fees tests

**What to build.** Tests for invoice balance, overpayment rejection, void rules, the four reminder stages, the four-reminder cap, manual-versus-job idempotency, composite FK rejection for `received_by`, and the section 10 fee permission-matrix rows.

**Acceptance criteria**

- [ ] Payment updates balance in the same transaction.
- [ ] Overpayment is rejected.
- [ ] Void is rejected when a payment exists.
- [ ] The four-reminder cap holds for the job and the manual endpoint.
- [ ] Permission-matrix rows for fee plans, invoices, payments, void, and fee reminders are covered.
- [ ] CI is green.

**Architecture sections.** 10, 11, 12.7, 17.

**Estimate.** 6 hours.

## Milestone 9 — Admission Assistant

Branch: `milestone/9-admissions`  
Depends on: M2, M3, M4  
Estimated hours: 60

WhatsApp admission conversations, FAQ answers, inquiries, staff alerts, and conversion to a student.

### M9-T1 — Migrations for admissions tables

**What to build.** Alembic upgrade and downgrade for `admission_assistant_settings`, `admission_faqs`, `admission_conversations`, `admission_inquiries`, and `staff_notifications`, with the section 9.3 composite FKs, checks, and indexes. The conversation row does not point back at the inquiry.

**Acceptance criteria**

- [ ] Upgrade creates the five tables with section 9.3 columns, checks, and indexes.
- [ ] One WhatsApp id has at most one open conversation per school.
- [ ] `UNIQUE (school_id, conversation_id)` holds where `conversation_id` is not null.
- [ ] Staff notification unique key `(school_id, kind, entity_id)` is present.
- [ ] Downgrade removes the five tables and leaves earlier tables intact.

**Architecture sections.** 9.1, 9.3, 17.

**Estimate.** 5 hours.

### M9-T2 — Admin APIs for assistant settings, FAQs, and conversations

**What to build.** `GET`/`PUT /api/v1/admissions/assistant`, FAQ list/create/patch, and conversation list/get. Enabling the assistant requires `form_url`. Accountant may GET inquiries and conversations; configuration stays admin-only.

**Acceptance criteria**

- [ ] Admin can read and save assistant settings.
- [ ] Enabling without `form_url` is rejected.
- [ ] Admin can create and patch FAQ rows; optional `topic` filter works.
- [ ] Admin and accountant can list and get conversations, with filter by `state`.
- [ ] Teacher receives `forbidden`.
- [ ] Writes insert an audit row in the same transaction.

**Architecture sections.** 9.3, 10, 11 (Admissions).

**Estimate.** 5 hours.

### M9-T3 — Conversation engine and matching rules

**What to build.** The Admission Assistant state machine and the exact matching rules of section 12.5: normalization, numbered menu, English keywords, Roman Urdu keywords, closed polite prefix and suffix sets, number match wins, conflicting menu items unmatched, no fuzzy search, translation, or language model. Unmatched `awaiting_topic` messages repeat the welcome text and numbered menu.

**Acceptance criteria**

- [ ] States follow the section 12.5 table.
- [ ] Normalized `1`, `2`, `3`, and `4` select Fees, Classes, Facilities, and Apply.
- [ ] English and Roman Urdu keywords match only as specified, including the closed polite sets.
- [ ] Number match wins over keywords.
- [ ] Two different menu items matching makes the message unmatched.
- [ ] An unmatched greeting repeats the welcome text and menu.
- [ ] Matching uses no fuzzy search, translation, or language model.
- [ ] The assistant does not call WhatsApp; it enqueues through messaging.

**Architecture sections.** 6, 12.3, 12.5, 12.6.

**Estimate.** 10 hours.

### M9-T4 — FAQ answers and missing-FAQ notification

**What to build.** On a matched FAQ topic, answer only from active FAQ rows for that school. If none exist, say that staff will follow up and create `admission_faq_missing`. Do not read fee plans, sections, or other modules to invent an answer. FAQ topic `admission_process` is supporting content when the parent chooses Apply; Apply itself starts collection.

**Acceptance criteria**

- [ ] A matched topic with an active FAQ sends that school’s answer.
- [ ] A matched topic with no active FAQ creates `admission_faq_missing` and does not invent an answer.
- [ ] Inactive FAQ rows are ignored.
- [ ] Apply starts collection rather than answering only from `admission_process`.

**Architecture sections.** 9.3 (`admission_faqs`, `staff_notifications`), 12.5.

**Estimate.** 4 hours.

### M9-T5 — Collection flow, inquiry creation, and form link

**What to build.** Collect guardian name, student name, grade, and phone. At `form_sent`, create the inquiry with status `new`, send the form link, and move to `completed`. Idempotency keys: `conversation:{conversation_id}:inbound:{inbound_message_id}` for each assistant reply and `conversation:{conversation_id}:form-link` for the form link. A later parent message appends to the open inquiry. Sending the form link does not promise a seat.

**Acceptance criteria**

- [ ] Each collection state stores a non-empty reply and advances one state per inbound message.
- [ ] Inquiry creation happens at `form_sent` with the collected fields and status `new`.
- [ ] Form-link send uses the documented idempotency key.
- [ ] Assistant replies use the per-inbound idempotency key.
- [ ] A later message with an open inquiry appends instead of inserting a second inquiry.
- [ ] Admission template sends require `wa_contacts.whatsapp_opt_in_at`.

**Architecture sections.** 9.3 (`admission_conversations`, `admission_inquiries`), 12.3, 12.5, 12.6.

**Estimate.** 6 hours.

### M9-T6 — Staff notifications API and staff WhatsApp alerts

**What to build.** `GET /api/v1/staff-notifications` (unread first) and `POST /api/v1/staff-notifications/{notification_id}/read`. When an inquiry becomes ready, insert `admission_inquiry_ready` and enqueue one `staff_alert` per active user with `alert_on_admission` true and `staff_phone_e164` set. Idempotency key `staff-alert:{inquiry_id}:user:{user_id}`. The in-app notification is still written when no staff user has a phone or the flag. The alert body names the school, student name, grade applied, and that an inquiry is ready. It does not include the parent’s full message text.

**Acceptance criteria**

- [ ] Admin can list notifications unread first and mark one read; a second read returns the same row.
- [ ] Teacher and accountant cannot view or mark staff notifications.
- [ ] Completing the same conversation twice does not insert a second notification.
- [ ] Each eligible staff user gets one `staff_alert` outbound row.
- [ ] The alert body omits the parent’s full message text.
- [ ] Outside the 24-hour window the send uses the approved `staff_alert` template; a missing template fails that row.

**Architecture sections.** 9.3 (`staff_notifications`, `users`), 10, 11, 12.3, 12.5.

**Estimate.** 5 hours.

### M9-T7 — Inquiry list, patch, reply, and convert

**What to build.** Inquiry list/get/patch, `POST .../reply`, and `POST .../convert`. Admin replies and converts. Accountant may GET. Reply enqueues through messaging and sets the conversation to `handed_off`. Convert creates the student, guardian, and enrollment through the students port, then sets `converted`. Reply idempotency key `inquiry:{inquiry_id}:reply:{client_token}`.

**Acceptance criteria**

- [ ] Admin and accountant can list and get inquiries; teacher cannot.
- [ ] Admin can patch status and extracted fields, reply, close, and convert.
- [ ] Reply sets the conversation to `handed_off` and the assistant stops prompting.
- [ ] Convert creates student, guardian, and enrollment, then sets inquiry status `converted`.
- [ ] Messaging chooses session text or template for the reply.
- [ ] Writes insert an audit row in the same transaction.

**Architecture sections.** 6 (public ports), 10, 11 (Admissions), 12.3, 12.5.

**Estimate.** 6 hours.

### M9-T8 — Wire InboundMessageReceived to admissions

**What to build.** In `app/wiring.py`, subscribe admissions to `InboundMessageReceived`. The messaging package does not import admissions. Admissions does not import the WhatsApp provider. When the assistant is disabled, an inbound admission message creates an inquiry for staff as a manual follow-up.

**Acceptance criteria**

- [ ] `wiring.py` is the only place that connects the inbound event to admissions.
- [ ] Architecture import tests still fail if admissions imports the provider or `graph.facebook.com`.
- [ ] An inbound message reaches the assistant when it is enabled.
- [ ] When `enabled` is false, the assistant does not start a conversation and an inbound admission message creates an inquiry for staff.

**Architecture sections.** 6, 8 (D5), 9.3 (`admission_assistant_settings`), 12.2, 12.6.

**Estimate.** 3 hours.

### M9-T9 — Web assistant settings, FAQs, inquiries, and notifications

**What to build.** Admin screens for assistant settings, FAQ content, inquiries, conversations, and staff notifications. Accountant can view inquiries and conversations.

**Acceptance criteria**

- [ ] Admin can enable the assistant, set `form_url` and welcome text, and edit FAQs.
- [ ] Admin can open an inquiry, reply, and convert.
- [ ] Admin can view and mark staff notifications.
- [ ] Accountant can view inquiries and conversations and cannot configure the assistant.
- [ ] Browser verification covers FAQ configuration and opening an inquiry.

**Architecture sections.** 7, 10, 11 (Admissions), 17.

**Estimate.** 8 hours.

### M9-T10 — Admissions tests

**What to build.** Tests for the matching table, a full conversation, FAQ answers, form-link send, staff notification, `staff_alert` enqueue, and the disabled-assistant path that creates an inquiry for staff. Fake provider only.

**Acceptance criteria**

- [ ] The matching table covers numbers, English keywords, Roman Urdu keywords, polite prefixes and suffixes, conflicts, and unmatched greetings.
- [ ] A full conversation reaches `form_sent`, creates the inquiry, sends the form link, and notifies staff.
- [ ] Disabled assistant creates an inquiry for staff and does not start a conversation.
- [ ] Permission-matrix rows for inquiries, assistant configuration, conversations, reply, convert, and staff notifications are covered.
- [ ] CI is green.

**Architecture sections.** 10, 12.5, 12.6, 17.

**Estimate.** 8 hours.

## Milestone 10 — Hardening, deployment, pilot

Branch: `milestone/10-launch`  
Depends on: M1 through M9  
Estimated hours: 71, plus two calendar weeks for the pilot class

Security review, privacy jobs, backups, production deploy, monitoring, end-to-end smoke, volume check, pilot, and operator docs.

### M10-T1 — Security review

**What to build.** Tenant isolation test on every staff endpoint, plus checks for rate limits, CSRF, secrets, and log redaction.

**Acceptance criteria**

- [ ] Every staff endpoint has a cross-tenant test that expects `not_found`.
- [ ] Login remains rate-limited per IP and per email; staff APIs have a per-user limit; the webhook is not limited in a way that drops Meta retries.
- [ ] CSRF is required on cookie-authenticated mutations.
- [ ] Production JWT keys, database users, and WhatsApp tokens are absent from source control.
- [ ] Log checks show no message bodies, tokens, passwords, dates of birth, or scores.
- [ ] CI is green.

**Architecture sections.** 3, 11, 13, 14, 17.

**Estimate.** 8 hours.

### M10-T2 — Privacy erasure, payload redaction, and token cleanup

**What to build.** Admin privacy erasure for a guardian or former student: anonymize name, date of birth, and phone, and redact related message bodies. Invoices keep amounts and dates with the student replaced by a non-identifying key when a payment exists. Beat jobs redact webhook payloads after 90 days and clean expired or revoked refresh tokens. Erasure is an audit event.

**Acceptance criteria**

- [ ] Erasure anonymizes the person and redacts related message bodies.
- [ ] Paid invoices keep amounts and dates and no longer identify the student.
- [ ] Erasure writes an audit row in the same transaction.
- [ ] Webhook payload JSON is redacted after 90 days; the event key and status remain.
- [ ] Token cleanup removes expired or revoked refresh tokens.
- [ ] These jobs do not send WhatsApp messages.

**Architecture sections.** 8 (D14), 9.3 (`webhook_events`, `refresh_tokens`), 12.7, 13.

**Estimate.** 6 hours.

### M10-T3 — Backup and restore scripts

**What to build.** Real `infra/scripts/backup.sh` and `restore.sh`: daily `pg_dump` in custom format via host cron, encryption before upload, offsite copy, sentinel file, and `alembic_version` in the backup log. Non-zero exit is visible. Keep 30 days. WAL archiving stays deferred.

**Acceptance criteria**

- [ ] Backup writes a custom-format dump, encrypts it, and copies it off the VPS.
- [ ] The backup log includes `SELECT version_num FROM alembic_version`.
- [ ] A successful backup writes a sentinel file.
- [ ] A failed backup exits non-zero.
- [ ] Restore follows the section 16 production restore steps onto a new data volume.
- [ ] Redis is not treated as a backup source.

**Architecture sections.** 3 (invariant 10), 8 (D14), 15, 16.

**Estimate.** 6 hours.

### M10-T4 — Restore drill

**What to build.** Execute the once-per-term restore drill and write it up: restore a dump into an empty local or temporary database, anonymize names, emails, phones, message bodies, and tokens, start workers only with the fake provider, and record duration.

**Acceptance criteria**

- [ ] The drill restores onto a non-production database, not the production volume.
- [ ] Names, emails, phones, message bodies, and tokens are replaced before any worker starts.
- [ ] Workers start only with the fake WhatsApp provider.
- [ ] Duration and notes are filed with the drill write-up.
- [ ] The drill does not point a worker at the production database.

**Architecture sections.** 3 (invariant 10), 13, 16.

**Estimate.** 4 hours.

### M10-T5 — Production Compose, Nginx TLS, firewall, and deploy steps

**What to build.** `docker-compose.prod.yml`, Nginx with TLS, host firewall with only 80 and 443 open, port 80 redirect to HTTPS, and the section 15 deploy steps. PostgreSQL and Redis publish no host ports. Staging Compose stays deferred.

**Acceptance criteria**

- [ ] Production Compose runs web, api, worker, beat, postgres, and redis on one VPS project.
- [ ] Nginx terminates TLS and routes `/` to web and `/api` plus `/webhooks` to api.
- [ ] Only ports 80 and 443 are open; 80 redirects to HTTPS.
- [ ] Database and Redis ports are unpublished.
- [ ] Deploy steps are: build images, backup and confirm sentinel, migrate with the migration role, start api then worker and beat then web, hit `/health/ready` and a staff login.
- [ ] Staging Compose is not required for this ticket.

**Architecture sections.** 5, 7, 15, 16.

**Estimate.** 8 hours.

### M10-T6 — Monitoring and alert scripts

**What to build.** Host scripts for the section 14 checks: external uptime of `/health/live`, `/health/ready` failure, backup sentinel older than 26 hours, burst of webhook signature failures, outbound rows moving to `failed`, oldest `queued` row older than 10 minutes, disk use above 80 percent, and container restarts.

**Acceptance criteria**

- [ ] Each listed alert condition has a script or documented check.
- [ ] Backup sentinel age above 26 hours alerts.
- [ ] The named events `webhook_signature_failed`, `webhook_duplicate`, `outbound_sent`, `outbound_retry`, and `outbound_failed` are countable from logs.
- [ ] Prometheus and Grafana are not required.

**Architecture sections.** 14.

**Estimate.** 5 hours.

### M10-T7 — Playwright end-to-end smoke suite

**What to build.** Playwright on the staff app against the fake provider: login, create and send a notice, create and send a homework notice, mark attendance, record a payment, configure an admission FAQ, open an inquiry, and import students as admin.

**Acceptance criteria**

- [ ] The suite covers every flow listed in architecture section 17 Web UI.
- [ ] The suite uses the fake provider and does not call Meta.
- [ ] CI can run the suite or a documented equivalent job stays green.

**Architecture sections.** 17.

**Estimate.** 8 hours.

### M10-T8 — Volume check of 500 messages

**What to build.** A bulk send of 500 messages through the fake provider. Measure queue delay from enqueue to provider call.

**Acceptance criteria**

- [ ] 500 outbound rows are inserted and processed.
- [ ] Queue delay is measured and recorded.
- [ ] No row is sent twice; rows with a provider message id are not posted again.
- [ ] The fake provider records 500 calls.

**Architecture sections.** 2, 12.1, 17, 18 (question 11).

**Estimate.** 4 hours.

### M10-T9 — Pilot

**What to build.** Onboard one school: data import, approved templates, one class for two weeks, and a feedback log.

**Acceptance criteria**

- [ ] The school has a WhatsApp number, token, and approved templates registered.
- [ ] Students for one class are imported.
- [ ] Staff use the system for that class for two weeks.
- [ ] Feedback is logged, including delivery failures and staff issues.
- [ ] Production workers use the school token; the drill rule about fake tokens does not apply to the live pilot.

**Architecture sections.** 1, 15, 16, 18 (questions 1, 5, 6).

**Estimate.** 16 hours of active work, plus two calendar weeks.

### M10-T10 — Runbook and admin guide

**What to build.** An operator runbook (deploy, backup, restore, suspend a school, bootstrap) and a school admin guide (users, import, notices, attendance, exams, fees, admissions, templates).

**Acceptance criteria**

- [ ] The runbook covers deploy, backup, restore, suspension plus refresh-token revocation, and first-admin bootstrap.
- [ ] The admin guide covers the staff workflows in the first-release scope.
- [ ] Both documents match the shipped screens and commands.

**Architecture sections.** 1, 10, 15, 16.

**Estimate.** 6 hours.

## Assumptions

1. Milestone 1 is complete and Milestone 2 is in progress on `milestone/2-messaging`. This file does not change that branch or its tickets.
2. Estimates are engineering hours for one developer, excluding Meta template-approval wait time. M10-T9 also needs two calendar weeks of classroom use.
3. M3-T4 ships the role-check framework and teacher-scope helper. The helper reads `teacher_assignments` after M4 creates that table; until then teacher-scope queries have no assignment rows.
4. M3-T7 is the admin API for templates and the message log deferred from M2. M2 keeps the CLI seed path until that API lands.
5. School-initiated template sends to enrolled guardians use `guardians.whatsapp_opt_in_at` once M4 exists. Admission sends use `wa_contacts.whatsapp_opt_in_at`. Staff alerts use `users.staff_phone_e164` and `alert_on_admission`.
6. Collecting a guardian phone at enrollment sets `whatsapp_opt_in_at` when the school has collected consent, as section 13 describes.
7. `citext` is enabled for `users.email`.
8. The application database role and the Alembic migration role are separate, as section 13 requires. Local Compose may still use one superuser until M10 production roles are created; M3-T1 still proves the audit grant rules.
9. Import in M4 requires the target section to already exist. Unknown sections are rejected rows.
10. Homework stays a notice with `notice_type = homework`. There is no separate homework module.
11. Permission-matrix tests are added in the milestone that first exposes each section 10 row, and M10-T1 rechecks tenant isolation on every endpoint.
12. Staging Compose, WAL archiving, row-level security, a payment gateway, and admission file uploads stay deferred, matching sections 1.1 and 18.
13. The pilot school already has a WhatsApp Business number and approved utility templates. A school without a number cannot go live on the section 8 D11 model.
14. Template language for the first release is the language already stored on `message_templates`. The product language list in section 18 question 6 is still open; tickets do not invent extra languages.
15. Result unpublish after parents have been notified does not send a correction message. Section 18 question 7 remains a product rule outside these tickets.
16. No ticket in this file adds a parent login, online checkout, or a second WhatsApp client.
