# School Automation System — Architecture

Status: Proposed  
Date: 2026-12-18

This document is the architecture for a multi-tenant school system. Staff use a web application. Parents communicate on WhatsApp. It specifies structure, data, APIs, and operations. It does not include application code.

## 1. Purpose and scope

The system runs many schools on one deployment. A school’s staff manage students, notices, attendance, exams, fees, results, and admissions. Parents receive school messages on WhatsApp and can send an admission inquiry to the school’s WhatsApp number.

In scope for the first release:

- Staff sign-in and role-based access for admin, teacher, and accountant
- Student records, guardians, sections, and teacher assignments, including an admin Excel or CSV student import
- Notices and other parent notifications delivered on WhatsApp
- Homework, sent as a notice whose `notice_type` is `homework`
- Attendance, exams, results, and fee invoices with manual payment recording
- Admission inquiries that arrive on WhatsApp, handled by the Admission Assistant, with staff WhatsApp alerts when an inquiry is ready
- Audit logs, daily backups, and a restore path

Out of scope for the first release:

- A parent login or parent mobile app
- Online payment checkout
- Learning content and timetables. Homework is in scope only as a notice type.
- Multiple regions active at the same time
- A separate deployable service per module

### 1.1 First-release scope

The first release runs on a single VPS. Production and local development are the environments that ship. A separate staging environment is deferred.

Backups in the first release are a daily `pg_dump`, encrypted, with an offsite copy. WAL archiving is deferred. The recovery point is the last successful daily dump, up to 24 hours. A restore uses that dump. Point-in-time recovery waits until WAL archiving is added.

Folder entries for a staging Compose file and a staging anonymize script are deferred with that environment. They are not first-release requirements.

## 2. Stack

| Concern | Choice |
| --- | --- |
| Staff UI | Next.js, Tailwind CSS, shadcn/ui |
| API | FastAPI, SQLAlchemy, Alembic |
| Database | PostgreSQL |
| Queue | Redis, Celery, Celery Beat |
| Parent channel | WhatsApp Cloud API |
| Staff auth | JWT (access and refresh), stored as HTTP-only cookies |
| Runtime | Docker Compose |
| Edge | Nginx with TLS on a VPS |

PostgreSQL is the source of truth. Redis holds the queue, short locks, and rate-limit counters. Losing Redis must not lose notices, invoices, or message intent. A Beat task re-queues database rows that are still waiting to send.

## 3. Style and invariants

The backend is a **modular monolith**: one FastAPI application, one database, one migration history, one Docker image. Several processes run that image: the API, the Celery worker, and Celery Beat. Modules talk through explicit service functions and a small in-process event bus. They do not share ORM models.

These invariants are mandatory. A change that breaks one of them needs a new architecture revision.

1. **Tenant on every school row.** Every tenant table has `school_id`. The value comes from the authenticated user’s token. Handlers ignore a client-supplied school id when it disagrees with the token, and respond as not found when a row belongs to another school.
2. **Composite tenant foreign keys.** A foreign key between tenant tables is `(school_id, id)`, backed by `UNIQUE (school_id, id)` on the parent. A student of school A cannot reference a section of school B.
3. **One WhatsApp client.** The only code that calls `graph.facebook.com` is `modules/messaging/providers/whatsapp.py`. Notices, fees, results, attendance, and admissions ask the messaging service to enqueue a message. They do not import the provider.
4. **Webhook signatures.** `POST /webhooks/whatsapp` computes `X-Hub-Signature-256` over the raw body with the Meta app secret and compares it with `hmac.compare_digest`. A failed check returns 401 and writes nothing.
5. **Idempotent webhooks.** Each provider event has a unique key. A duplicate insert is committed as a no-op and still returns 200. Status updates move forward only (`sent` → `delivered` → `read`) and only for the matching provider message id.
6. **Retries reuse the same outbound row.** A send has one `outbound_messages` row and one idempotency key. Retries update that row. They do not insert a second message. A row that already has a provider message id is never posted to WhatsApp again.
7. **Templates outside the 24-hour window.** Messaging records the last inbound time per school and WhatsApp id. A free-form session message is allowed only inside 24 hours of that timestamp. Outside the window, messaging sends an approved template. If the template is missing, the row fails terminally. Callers cannot override this.
8. **Role checks live in services.** Hiding a button in the UI is not access control. Each use case checks the role and, for teachers, assignment to the section or subject.
9. **Audit writes are part of the same transaction** as the business write they describe. The application database role may insert and select from `audit_logs` and may not update or delete those rows.
10. **Backups are restorable.** The first release takes a daily `pg_dump`, encrypts it, and copies it off the VPS. A restore drill uses a copy and must not start workers with production WhatsApp tokens. WAL archiving is deferred.

## 4. System context

Staff work in the browser. Parents stay on WhatsApp. Meta is the only external system in the first release. Payment gateways and email are not part of this context.

```mermaid
flowchart LR
  admin[School admin]
  teacher[Teacher]
  accountant[Accountant]
  parent[Parent]
  system[School Automation System]
  meta[WhatsApp Cloud API]

  admin -->|HTTPS staff app| system
  teacher -->|HTTPS staff app| system
  accountant -->|HTTPS staff app| system
  parent -->|WhatsApp| meta
  meta -->|Inbound webhooks| system
  system -->|Outbound messages| meta
```

The staff browser never calls WhatsApp. The parent never calls the staff API.

## 5. Container diagram

Nginx is the only public process. PostgreSQL and Redis have no published host ports in production. The worker performs outbound WhatsApp calls because sends are asynchronous. The API process includes the messaging module so it can verify webhooks, store the event, and enqueue a Celery task. The worker applies the event. The API does not contain a second WhatsApp client.

```mermaid
flowchart TB
  staff[Staff browser]
  meta[WhatsApp Cloud API]

  subgraph vps [VPS]
    nginx[Nginx]
    subgraph compose [Docker Compose network]
      web[Next.js staff UI]
      api[FastAPI modular monolith]
      worker[Celery worker]
      beat[Celery Beat]
      pg[(PostgreSQL)]
      redis[(Redis)]
    end
  end

  staff -->|HTTPS| nginx
  meta -->|Signed webhooks| nginx
  nginx -->|/| web
  nginx -->|/api and /webhooks| api
  api --> pg
  api --> redis
  worker --> pg
  worker --> redis
  worker -->|Graph API send| meta
  beat --> redis
  web -->|Same-origin /api| nginx
```

One image is used for `api`, `worker`, and `beat`. The command differs. A single image keeps migrations and module code on the same version as the workers that send messages.

## 6. Backend modules

| Module | Responsibility | Depends on |
| --- | --- | --- |
| `auth` | Login, cookies, users, roles, request school context | Shared kernel only |
| `students` | Students, guardians, sections, subjects, enrollments, teacher assignments, Excel or CSV student import | `auth` context |
| `notices` | Draft and send notices, including homework notices, expand the audience to guardians | `students`, messaging port |
| `attendance` | Section sessions and marks; optional absence alerts | `students`, messaging port |
| `exams` | Exams, exam subjects (including exam date and syllabus), draft scores, exam date reminders | `students`, messaging port |
| `results` | Publish results and notify parents | `exams`, `students`, messaging port |
| `fees` | Fee plans, invoices, manual payments, due reminders | `students`, messaging port |
| `admissions` | Admission Assistant, FAQ content, inquiries, staff replies, staff notifications, staff WhatsApp alerts, convert an inquiry into a student | `students`, messaging port |
| `messaging` | Templates, 24-hour policy, outbound state machine, webhook inbox, WhatsApp provider | Shared kernel only |

`auth` is middleware and a user directory. Domain modules read the current principal from the request context. Arrows below are domain dependencies, not “imports auth”.

The composition root (`app/wiring.py`) is the only place that connects messaging events to admissions. The messaging package does not import the admissions package. Admissions does not import the WhatsApp provider.

```mermaid
flowchart TB
  students[students]
  notices[notices]
  attendance[attendance]
  exams[exams]
  results[results]
  fees[fees]
  admissions[admissions]
  messaging[messaging]
  provider[whatsapp provider]

  notices --> students
  attendance --> students
  exams --> students
  results --> exams
  results --> students
  fees --> students
  admissions --> students

  notices -.->|enqueue| messaging
  attendance -.->|enqueue| messaging
  exams -.->|enqueue| messaging
  results -.->|enqueue| messaging
  fees -.->|enqueue| messaging
  admissions -.->|enqueue| messaging
  messaging -.->|InboundMessageReceived| admissions
  messaging --> provider
```

Solid arrows are synchronous in-process calls. Dotted arrows are the messaging port or the inbound event. The provider box is the only Graph API caller.

### Public ports

Other modules may call:

- `MessagingPort.enqueue(command) -> OutboundRef`
- `StudentsPort.get_audience(...)` and `StudentsPort.create_from_admission(...)`
- `ExamsPort.get_scores(school_id, exam_id)`

`EnqueueCommand` carries `school_id`, `idempotency_key`, `source_module`, `source_id`, `to_e164`, `intent`, and template variables. It does not carry a raw Graph API payload. Messaging chooses session text or an approved template.

`InboundMessageReceived` carries `school_id`, `inbound_message_id`, `wa_id`, text, and received time. The Admission Assistant advances the conversation, answers from FAQ content, collects the application fields, and enqueues replies. A staff reply is a new `enqueue` call. An inquiry-ready staff alert is also an `enqueue` call, with intent `staff_alert`.

### Shared kernel

`app/core` holds configuration, the database session, password hashing, JWT, the school context, the error schema, structured logging, and time. It contains no school business rules and no WhatsApp types.

## 7. Proposed folder structure

```text
schoolsystem/
  docs/
    architecture.md
  apps/
    web/
      src/app/                      # Next.js App Router, staff routes
      src/components/ui/            # shadcn/ui
      src/features/
        auth/
        students/
        notices/
        attendance/
        exams/
        fees/
        results/
        admissions/
        messages/                   # delivery views only
      src/lib/api.ts
    api/
      app/
        main.py
        wiring.py                   # composition root
        core/
        modules/
          auth/
          students/
          notices/
          attendance/
          exams/
          fees/
          results/
          admissions/
          messaging/
            router.py               # webhook and template registry
            service.py              # enqueue, policy, status
            policy.py               # 24-hour window and template choice
            tasks.py                # Celery send, retry, and webhook processing
            providers/
              whatsapp.py           # sole Cloud API client
              fake.py               # local and CI provider
        worker.py                   # Celery app and Beat schedule
      alembic/
      tests/
        unit/
        integration/
        architecture/               # import-boundary tests
        fixtures/webhooks/
  infra/
    compose/
      docker-compose.yml
      docker-compose.staging.yml
      docker-compose.prod.yml
    nginx/
      nginx.conf
    scripts/
      backup.sh
      restore.sh
      anonymize_staging.sql
```

Each backend module uses the same internal layout: `router.py`, `service.py`, `models.py`, `schemas.py`, and `permissions.py`. Models are imported by that module and by Alembic’s model registry, not by sibling modules.

The web app is a staff UI. Feature folders mirror the backend modules so a notice screen does not grow its own copy of fee or WhatsApp rules.

`docker-compose.staging.yml` and `anonymize_staging.sql` are deferred with the staging environment. The first release uses `docker-compose.yml` locally and `docker-compose.prod.yml` on the VPS.

## 8. Key decisions

| ID | Decision | Reason |
| --- | --- | --- |
| D1 | Modular monolith, one deployable API | School workflows share one transaction: a notice, its outbound rows, and its audit row commit together. A network of services would split that work before the team needs independent scaling. |
| D2 | Shared database, shared schema, `school_id` on tenant rows | One backup, one migration stream, and straightforward reporting per school. Isolation is a constraint and an index rule, not a separate database per school. |
| D3 | School id comes from the JWT | A path or body school id is an insecure direct object reference waiting to happen. Cross-tenant reads return the same not-found response as a missing id. |
| D4 | Composite foreign keys on `(school_id, id)` | Application filters can be forgotten. The database then still rejects a cross-school reference. |
| D5 | Messaging is the WhatsApp boundary | Template policy, signatures, idempotency, and retries stay in one module. A CI import test fails the build if another module references the provider or `graph.facebook.com`. |
| D6 | Transactional outbox | The use case inserts `outbound_messages` in the same transaction as the notice, invoice reminder, or inquiry reply. Celery is notified after commit. A worker crash leaves a durable row to retry. |
| D7 | Celery results are off | Delivery state lives on `outbound_messages`. A Redis result backend would be a second source of truth. |
| D8 | Send state machine with `biz_opaque_callback_data` | The outbound id is sent as callback data and echoed on status webhooks. A lost HTTP response is healed when the webhook arrives. The row is not sent again once a provider message id exists. |
| D9 | Webhook inbox | Signature check, then insert of the event key as `pending`, then enqueue `process_webhook_event`, then 200. The HTTP handler does not apply the event. The worker applies it. Processing is repeatable. Meta retries are expected. A Beat sweep re-enqueues events that stayed `pending`. |
| D10 | HTTP-only JWT cookies on one site | Nginx serves the UI and the API on the same origin. Tokens are not stored in `localStorage`. Mutations require a CSRF token. Access tokens last 15 minutes. Refresh tokens last 14 days, are rotated, and are stored only as a hash. |
| D11 | One Meta app, one webhook URL, one number per school | The webhook routes on `metadata.phone_number_id` to `schools.whatsapp_phone_number_id`. Each school uses its own WhatsApp number and token. The app secret is platform-wide and is the HMAC key. |
| D12 | Parents have no staff login | The parent channel is WhatsApp. This removes a second identity system from the first release. |
| D13 | Manual fee payments | An accountant records cash or bank payments. Checkout can be added later behind the fees module without changing messaging. |
| D14 | Host cron for backups, Beat for domain jobs | Backup must run when the application is down. Beat handles send retries, fee due reminders, exam date reminders, the pending webhook sweep, token cleanup, and payload redaction. |
| D15 | Fake WhatsApp provider in local and CI | Tests never call Meta. Production tokens are not present in local or CI. A separate staging environment, and its Meta test number, are deferred. |
| D16 | Application-enforced tenancy now, row-level security later | Every repository method takes `school_id` with no default. PostgreSQL row-level security is a second layer to add after the query style is stable, because pooled connections and `SET` context are easy to get wrong if introduced on day one. |

## 9. Data model

### 9.1 Conventions

- Primary keys are UUIDs generated in the application.
- Tenant tables include `school_id UUID NOT NULL REFERENCES schools(id) ON DELETE RESTRICT` and `UNIQUE (school_id, id)`.
- Child foreign keys use `FOREIGN KEY (school_id, parent_id) REFERENCES parent(school_id, id) ON DELETE RESTRICT` unless a table below says otherwise.
- Timestamps are `timestamptz`, stored in UTC. The UI renders them in `schools.timezone`.
- Mutable tables have `created_at` and `updated_at`. Append-only tables have `created_at` only.
- Phone numbers are E.164.
- Deletes of students are status changes or a privacy anonymize flow (section 12). Application APIs do not `DELETE` a school.

### 9.2 ER diagram

`schools` is the tenant root and has no `school_id`. Every other entity in the diagram is tenant data and carries `school_id`. `webhook_events.school_id` is nullable only when the phone number id matches no school; the event is still stored and marked ignored.

The drawing shows the entities that carry relationships across modules. Line-item and session tables (`notice_audiences`, `exam_subjects`, `result_publications`, `fee_plans`, `fee_plan_items`, `refresh_tokens`, `admission_assistant_settings`) are specified in the catalog below and follow the same `school_id` rule.

Outbound messages point at the originating record with `(source_module, source_id)` rather than a foreign key to every module.

```mermaid
erDiagram
  SCHOOLS ||--o{ USERS : employs
  SCHOOLS ||--o{ SECTIONS : offers
  SCHOOLS ||--o{ SUBJECTS : teaches
  SCHOOLS ||--o{ STUDENTS : enrolls
  SCHOOLS ||--o{ GUARDIANS : records
  SCHOOLS ||--o{ NOTICES : publishes
  SCHOOLS ||--o{ ATTENDANCE_SESSIONS : takes
  SCHOOLS ||--o{ EXAMS : holds
  SCHOOLS ||--o{ INVOICES : bills
  SCHOOLS ||--o{ ADMISSION_INQUIRIES : receives
  SCHOOLS ||--o{ ADMISSION_FAQS : publishes
  SCHOOLS ||--o{ ADMISSION_CONVERSATIONS : hosts
  SCHOOLS ||--o{ STAFF_NOTIFICATIONS : alerts
  SCHOOLS ||--o{ OUTBOUND_MESSAGES : sends
  SCHOOLS ||--o{ INBOUND_MESSAGES : stores
  SCHOOLS ||--o{ MESSAGE_TEMPLATES : registers
  SCHOOLS ||--o{ WA_CONTACTS : tracks
  SCHOOLS ||--o{ AUDIT_LOGS : records
  SCHOOLS |o--o{ WEBHOOK_EVENTS : routes

  USERS ||--o{ TEACHER_ASSIGNMENTS : assigned
  SECTIONS ||--o{ TEACHER_ASSIGNMENTS : staffed_by
  SECTIONS ||--o{ ENROLLMENTS : contains
  STUDENTS ||--o{ ENROLLMENTS : has
  STUDENTS ||--o{ GUARDIANS : contacted_via
  STUDENTS ||--o{ ATTENDANCE_MARKS : marked
  ATTENDANCE_SESSIONS ||--o{ ATTENDANCE_MARKS : contains
  EXAMS ||--o{ SCORES : includes
  STUDENTS ||--o{ SCORES : receives
  STUDENTS ||--o{ INVOICES : billed
  INVOICES ||--o{ PAYMENTS : receives
  INBOUND_MESSAGES |o--o| ADMISSION_INQUIRIES : opens
  WA_CONTACTS ||--o{ ADMISSION_CONVERSATIONS : talks
  ADMISSION_CONVERSATIONS |o--o| ADMISSION_INQUIRIES : completes
  ADMISSION_INQUIRIES ||--o{ STAFF_NOTIFICATIONS : alerts
  WA_CONTACTS ||--o{ OUTBOUND_MESSAGES : destination

  SCHOOLS {
    uuid id PK
    string slug UK
    string whatsapp_phone_number_id UK
  }
  USERS {
    uuid id PK
    uuid school_id FK
    string email UK
    string role
  }
  STUDENTS {
    uuid id PK
    uuid school_id FK
    string admission_no
  }
  GUARDIANS {
    uuid id PK
    uuid school_id FK
    uuid student_id FK
    string phone_e164
  }
  SECTIONS {
    uuid id PK
    uuid school_id FK
    string academic_year
  }
  ENROLLMENTS {
    uuid id PK
    uuid school_id FK
    uuid student_id FK
    uuid section_id FK
  }
  NOTICES {
    uuid id PK
    uuid school_id FK
    uuid created_by FK
    string notice_type
    string status
  }
  ATTENDANCE_SESSIONS {
    uuid id PK
    uuid school_id FK
    uuid section_id FK
    date session_date
  }
  ATTENDANCE_MARKS {
    uuid id PK
    uuid school_id FK
    uuid session_id FK
    uuid student_id FK
  }
  EXAMS {
    uuid id PK
    uuid school_id FK
    string academic_year
  }
  SCORES {
    uuid id PK
    uuid school_id FK
    uuid exam_id FK
    uuid student_id FK
  }
  INVOICES {
    uuid id PK
    uuid school_id FK
    uuid student_id FK
    string status
  }
  PAYMENTS {
    uuid id PK
    uuid school_id FK
    uuid invoice_id FK
    numeric amount
  }
  ADMISSION_INQUIRIES {
    uuid id PK
    uuid school_id FK
    string guardian_phone
    string status
  }
  ADMISSION_FAQS {
    uuid id PK
    uuid school_id FK
    string topic
    string answer
  }
  ADMISSION_CONVERSATIONS {
    uuid id PK
    uuid school_id FK
    string wa_id
    string state
  }
  STAFF_NOTIFICATIONS {
    uuid id PK
    uuid school_id FK
    string kind
    uuid entity_id
  }
  OUTBOUND_MESSAGES {
    uuid id PK
    uuid school_id FK
    string idempotency_key UK
    string status
  }
  INBOUND_MESSAGES {
    uuid id PK
    uuid school_id FK
    string provider_message_id UK
  }
  WEBHOOK_EVENTS {
    uuid id PK
    uuid school_id FK
    string provider_event_key UK
  }
  AUDIT_LOGS {
    bigint id PK
    uuid school_id FK
    uuid actor_user_id FK
    string action
  }
  MESSAGE_TEMPLATES {
    uuid id PK
    uuid school_id FK
    string wa_template_name
  }
  WA_CONTACTS {
    uuid id PK
    uuid school_id FK
    string wa_id
    timestamptz last_inbound_at
    timestamptz whatsapp_opt_in_at
  }
  TEACHER_ASSIGNMENTS {
    uuid id PK
    uuid school_id FK
    uuid user_id FK
    uuid section_id FK
  }
  SUBJECTS {
    uuid id PK
    uuid school_id FK
    string name
  }
```

### 9.3 Tables

#### schools

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| name | text | NOT NULL |
| slug | text | NOT NULL, UNIQUE |
| timezone | text | NOT NULL |
| whatsapp_phone_number_id | text | UNIQUE, nullable until the number is connected |
| whatsapp_business_account_id | text | |
| whatsapp_access_token | text | NOT NULL once connected. Stored encrypted at rest by the application |
| status | text | NOT NULL, CHECK in (`active`, `suspended`) |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (slug)`, `UNIQUE (whatsapp_phone_number_id)`.

This table has no `school_id`. It is the tenant.

#### users

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| email | citext | NOT NULL, UNIQUE |
| password_hash | text | NOT NULL |
| full_name | text | NOT NULL |
| role | text | NOT NULL, CHECK in (`admin`, `teacher`, `accountant`) |
| is_active | boolean | NOT NULL DEFAULT true |
| staff_phone_e164 | text | Optional. E.164. Required when `alert_on_admission` is true |
| alert_on_admission | boolean | NOT NULL DEFAULT false |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (email)`, `UNIQUE (school_id, id)`, `(school_id, role)`, `(school_id, alert_on_admission)` where `alert_on_admission` is true and `is_active` is true.

Email is globally unique so sign-in is email and password. One user belongs to one school and has one role. `staff_phone_e164` is the WhatsApp number for staff alerts. A user with `alert_on_admission` true receives a `staff_alert` template when an admission inquiry becomes ready. Setting the phone and the flag is the school’s consent record for that staff send. Staff alerts do not use `guardians.whatsapp_opt_in_at`.

#### refresh_tokens

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| user_id | uuid | NOT NULL, FK (school_id, user_id) → users |
| token_hash | text | NOT NULL, UNIQUE |
| expires_at | timestamptz | NOT NULL |
| revoked_at | timestamptz | |
| created_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (token_hash)`, `(school_id, user_id, expires_at)`.

#### subjects

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| name | text | NOT NULL |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, name)`, `UNIQUE (school_id, id)`.

#### sections

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| academic_year | text | NOT NULL |
| grade_label | text | NOT NULL |
| name | text | NOT NULL |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, academic_year, grade_label, name)`, `UNIQUE (school_id, id)`.

A section is “Grade 5 / A” for one academic year. A separate class table is unnecessary at this size.

#### teacher_assignments

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| user_id | uuid | NOT NULL, FK (school_id, user_id) → users |
| section_id | uuid | NOT NULL, FK (school_id, section_id) → sections |
| subject_id | uuid | NULL, FK (school_id, subject_id) → subjects. NULL means class teacher for the section |
| created_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, user_id, section_id, subject_id)`, `(school_id, user_id)`, `(school_id, section_id)`.

The assigned user must have role `teacher`. Admins are not given assignment rows; their scope is the whole school.

#### students

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| admission_no | text | NOT NULL |
| first_name | text | NOT NULL |
| last_name | text | NOT NULL |
| date_of_birth | date | |
| gender | text | |
| status | text | NOT NULL, CHECK in (`active`, `withdrawn`), DEFAULT `active` |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, admission_no)`, `UNIQUE (school_id, id)`, `(school_id, status)`.

#### guardians

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| student_id | uuid | NOT NULL, FK (school_id, student_id) → students |
| full_name | text | NOT NULL |
| phone_e164 | text | NOT NULL |
| relationship | text | NOT NULL |
| is_primary | boolean | NOT NULL DEFAULT false |
| whatsapp_opt_in_at | timestamptz | Required before a template send |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, student_id, phone_e164)`, `(school_id, phone_e164)`, partial `UNIQUE (school_id, student_id) WHERE is_primary`.

#### enrollments

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| student_id | uuid | NOT NULL, FK |
| section_id | uuid | NOT NULL, FK |
| started_on | date | NOT NULL |
| ended_on | date | |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: partial `UNIQUE (school_id, student_id) WHERE ended_on IS NULL`, `(school_id, section_id)`.

#### notices

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| title | text | NOT NULL |
| body | text | NOT NULL |
| notice_type | text | NOT NULL, CHECK in (`general`, `homework`), DEFAULT `general` |
| audience_scope | text | NOT NULL, CHECK in (`school`, `section`, `students`) |
| status | text | NOT NULL, CHECK in (`draft`, `queued`, `completed`, `failed`) |
| created_by | uuid | NOT NULL, FOREIGN KEY (school_id, created_by) REFERENCES users (school_id, id) |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, id)`, `(school_id, created_at DESC)`, `(school_id, notice_type, created_at DESC)`.

Homework is sent as a notice. A homework assignment is a `notices` row with `notice_type = homework`. There is no separate homework module, homework table, or homework WhatsApp client. The send path, audience expansion, and delivery status are the same as a general notice.

#### notice_audiences

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| notice_id | uuid | NOT NULL, FK (school_id, notice_id) → notices |
| section_id | uuid | NULL, FK |
| student_id | uuid | NULL, FK |
| created_at | timestamptz | NOT NULL |

Constraints: CHECK that matches `audience_scope` (section id set, student id set, or both null for a whole-school notice).

Indexes: `(school_id, notice_id)`.

#### attendance_sessions

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| section_id | uuid | NOT NULL, FK |
| session_date | date | NOT NULL |
| taken_by | uuid | NOT NULL, FOREIGN KEY (school_id, taken_by) REFERENCES users (school_id, id) |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, section_id, session_date)`, `UNIQUE (school_id, id)`.

#### attendance_marks

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| session_id | uuid | NOT NULL, FK |
| student_id | uuid | NOT NULL, FK |
| status | text | NOT NULL, CHECK in (`present`, `absent`, `late`, `excused`) |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, session_id, student_id)`, `(school_id, student_id, session_id)`.

The student must have an open enrollment in the session’s section. The service checks that.

#### exams

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| name | text | NOT NULL |
| academic_year | text | NOT NULL |
| starts_on | date | |
| ends_on | date | |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, academic_year, name)`, `UNIQUE (school_id, id)`.

#### exam_subjects

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| exam_id | uuid | NOT NULL, FK |
| subject_id | uuid | NOT NULL, FK |
| max_marks | numeric(6,2) | NOT NULL, CHECK > 0 |
| exam_date | date | The sitting date for this subject. Null until scheduled |
| syllabus | text | Syllabus text for this subject sitting. Null when the school has not entered it |
| created_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, exam_id, subject_id)`, `(school_id, exam_date)`.

An exam date reminder is sent only when `exam_date` is set. The reminder lists the subject name, `exam_date`, and `syllabus`. When `syllabus` is null, the reminder states that the syllabus is not listed.

#### scores

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| exam_id | uuid | NOT NULL, FK |
| subject_id | uuid | NOT NULL, FK |
| student_id | uuid | NOT NULL, FK |
| marks | numeric(6,2) | NOT NULL, CHECK >= 0 |
| entered_by | uuid | NOT NULL, FOREIGN KEY (school_id, entered_by) REFERENCES users (school_id, id) |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, exam_id, student_id, subject_id)`, `(school_id, student_id)`.

`marks <= max_marks` is enforced in the exams service using `exam_subjects.max_marks`. After a result publication exists, score writes are rejected until an admin unpublishes.

#### result_publications

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| exam_id | uuid | NOT NULL, FK |
| published_by | uuid | NOT NULL, FK → users |
| published_at | timestamptz | NOT NULL |
| unpublished_at | timestamptz | |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: partial `UNIQUE (school_id, exam_id) WHERE unpublished_at IS NULL`.

#### fee_plans

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| name | text | NOT NULL |
| academic_year | text | NOT NULL |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, academic_year, name)`, `UNIQUE (school_id, id)`.

#### fee_plan_items

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| fee_plan_id | uuid | NOT NULL, FK |
| label | text | NOT NULL |
| amount | numeric(12,2) | NOT NULL, CHECK > 0 |
| created_at | timestamptz | NOT NULL |

Indexes: `(school_id, fee_plan_id)`.

#### invoices

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| student_id | uuid | NOT NULL, FK |
| fee_plan_id | uuid | NOT NULL, FK |
| due_on | date | NOT NULL |
| status | text | NOT NULL, CHECK in (`issued`, `partial`, `paid`, `void`) |
| total | numeric(12,2) | NOT NULL, CHECK >= 0 |
| balance | numeric(12,2) | NOT NULL, CHECK >= 0 |
| reminders_sent | integer | NOT NULL DEFAULT 0, CHECK >= 0 AND <= 4 |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, id)`, `(school_id, student_id, status)`, `(school_id, due_on, status)`.

Balance is updated in the same transaction as a payment. `void` is allowed only when no payment rows exist. `reminders_sent` counts reminder stages that have been enqueued for this invoice. It never exceeds 4. A paid or void invoice does not receive further reminders.

#### payments

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| invoice_id | uuid | NOT NULL, FK |
| amount | numeric(12,2) | NOT NULL, CHECK > 0 |
| method | text | NOT NULL, CHECK in (`cash`, `bank`, `other`) |
| reference | text | |
| received_by | uuid | NOT NULL, FOREIGN KEY (school_id, received_by) REFERENCES users (school_id, id) |
| received_at | timestamptz | NOT NULL |
| created_at | timestamptz | NOT NULL |

Indexes: `(school_id, invoice_id)`, `(school_id, received_at)`.

The service rejects a payment that would make the sum of payments exceed `invoices.total`.

#### admission_inquiries

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| inbound_message_id | uuid | NULL, FK → inbound_messages |
| conversation_id | uuid | NULL, FOREIGN KEY (school_id, conversation_id) REFERENCES admission_conversations (school_id, id) |
| guardian_name | text | |
| guardian_phone | text | NOT NULL |
| wa_id | text | NOT NULL |
| student_name | text | |
| grade_applied | text | |
| message | text | NOT NULL |
| status | text | NOT NULL, CHECK in (`new`, `contacted`, `converted`, `closed`) |
| student_id | uuid | NULL, set when converted, FK |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `(school_id, status, created_at DESC)`, `(school_id, wa_id, status)`, `UNIQUE (school_id, id)`, `UNIQUE (school_id, conversation_id)` where `conversation_id` is not null.

The Admission Assistant creates the inquiry when the conversation reaches `form_sent`. A later inbound message from the same `wa_id` with an open inquiry (`new` or `contacted`) appends to that inquiry instead of inserting a second one.

#### admission_assistant_settings

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE |
| enabled | boolean | NOT NULL DEFAULT false |
| form_url | text | NOT NULL when `enabled` is true |
| welcome_text | text | NOT NULL |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id)`, `UNIQUE (school_id, id)`.

`form_url` is the admission form link the assistant sends. The assistant does not start a conversation while `enabled` is false. In that case an inbound admission message creates an inquiry for staff, as a manual follow-up.

#### admission_faqs

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| topic | text | NOT NULL, CHECK in (`fees`, `classes`, `facilities`, `admission_process`) |
| question | text | NOT NULL |
| answer | text | NOT NULL |
| sort_order | integer | NOT NULL DEFAULT 0 |
| is_active | boolean | NOT NULL DEFAULT true |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, id)`, `(school_id, topic, is_active, sort_order)`.

The assistant answers only from active FAQ rows for that school. It does not read fee plans, sections, or other modules to invent an answer.

#### admission_conversations

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| wa_id | text | NOT NULL |
| state | text | NOT NULL, CHECK in (`awaiting_topic`, `collecting_guardian_name`, `collecting_student_name`, `collecting_grade`, `collecting_phone`, `form_sent`, `completed`, `handed_off`) |
| guardian_name | text | |
| student_name | text | |
| grade_applied | text | |
| phone_e164 | text | |
| last_inbound_message_id | uuid | NULL, FK → inbound_messages |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, id)`, partial `UNIQUE (school_id, wa_id) WHERE state NOT IN ('completed', 'handed_off')`, `(school_id, state, updated_at DESC)`.

One WhatsApp id has at most one open conversation per school. The inquiry points at the conversation through `admission_inquiries.conversation_id`. The conversation row does not point back, so the two tables do not form a foreign-key cycle.

#### staff_notifications

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| kind | text | NOT NULL, CHECK in (`admission_inquiry_ready`, `admission_faq_missing`) |
| entity_type | text | NOT NULL |
| entity_id | uuid | NOT NULL |
| read_at | timestamptz | |
| created_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, kind, entity_id)`, `(school_id, read_at, created_at DESC)`.

The unique key makes the staff notification idempotent. Completing the same conversation twice does not insert a second notification.

When the notification kind is `admission_inquiry_ready`, admissions also enqueues one `staff_alert` outbound message per active user in that school whose `alert_on_admission` is true and whose `staff_phone_e164` is set. Those sends go through messaging. The in-app notification is still written when no staff user has a phone or the flag.

#### message_templates

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| intent | text | NOT NULL, CHECK in (`notice`, `homework`, `attendance_absent`, `fee_due`, `exam_reminder`, `result_published`, `admission_followup`, `admission_form`, `staff_alert`) |
| wa_template_name | text | NOT NULL |
| language | text | NOT NULL |
| status | text | NOT NULL, CHECK in (`approved`) |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, intent, language)`, `UNIQUE (school_id, wa_template_name, language)`.

The registry stores templates Meta has already approved. The first release does not submit templates through the API. Only `approved` rows exist, which is why the check has one value: an unapproved name must not be inserted.

#### wa_contacts

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| wa_id | text | NOT NULL |
| phone_e164 | text | |
| last_inbound_at | timestamptz | |
| whatsapp_opt_in_at | timestamptz | Set on the first inbound message. Null until then. |
| opt_in_source | text | NULL, CHECK in (`inbound_message`) |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (school_id, wa_id)`.

`last_inbound_at` is the 24-hour window clock. Messaging updates it when an inbound message is stored.

For an admission inquiry, the first inbound message from that WhatsApp id counts as opt-in. Messaging records it on `wa_contacts`: if `whatsapp_opt_in_at` is null, it sets `whatsapp_opt_in_at` to the inbound time and `opt_in_source` to `inbound_message`. A later inbound message does not move `whatsapp_opt_in_at`. An admission template send requires this timestamp. Enrolled guardians still use `guardians.whatsapp_opt_in_at` for school-initiated template sends.

#### outbound_messages

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK, UNIQUE (school_id, id) |
| idempotency_key | text | NOT NULL |
| source_module | text | NOT NULL |
| source_id | uuid | NOT NULL |
| to_e164 | text | NOT NULL |
| wa_id | text | NOT NULL |
| mode | text | NOT NULL, CHECK in (`session`, `template`) |
| template_intent | text | |
| body | text | |
| status | text | NOT NULL, CHECK in (`queued`, `sending`, `retry_wait`, `sent`, `delivered`, `read`, `failed`, `cancelled`) |
| attempt_count | integer | NOT NULL DEFAULT 0 |
| next_retry_at | timestamptz | |
| locked_at | timestamptz | |
| provider_message_id | text | UNIQUE, nullable |
| last_error | text | |
| request_id | text | |
| created_at, updated_at | timestamptz | NOT NULL |

Indexes:

- `UNIQUE (school_id, idempotency_key)`
- `UNIQUE (provider_message_id)`
- partial `(status, next_retry_at) WHERE status IN ('queued', 'retry_wait')`
- `(school_id, source_module, source_id)`

Idempotency key examples:

- `notice:{notice_id}:to:{e164}`
- `attendance:{session_id}:student:{student_id}:absent`
- `invoice:{invoice_id}:reminder:{reminder_stage}` where `reminder_stage` is `due_minus_3`, `due`, `due_plus_3`, or `due_plus_7`
- `result:{exam_id}:student:{student_id}:to:{e164}`
- `inquiry:{inquiry_id}:reply:{client_token}`
- `exam-subject:{exam_subject_id}:date-reminder:{exam_date}:student:{student_id}:to:{e164}`
- `conversation:{conversation_id}:inbound:{inbound_message_id}`
- `conversation:{conversation_id}:form-link`
- `staff-alert:{inquiry_id}:user:{user_id}`

One notice to one guardian is one row even if that guardian has two children in the audience. The body names the children.

#### inbound_messages

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NOT NULL, FK |
| provider_message_id | text | NOT NULL, UNIQUE |
| wa_id | text | NOT NULL |
| phone_e164 | text | |
| body | text | |
| received_at | timestamptz | NOT NULL |
| created_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (provider_message_id)`, `(school_id, wa_id, received_at DESC)`.

#### webhook_events

| Column | Type | Constraints |
| --- | --- | --- |
| id | uuid | PK |
| school_id | uuid | NULL, FK |
| provider_event_key | text | NOT NULL, UNIQUE |
| payload | jsonb | NOT NULL |
| processing_status | text | NOT NULL, CHECK in (`pending`, `processed`, `ignored`) |
| processed_at | timestamptz | |
| created_at | timestamptz | NOT NULL |

Indexes: `UNIQUE (provider_event_key)`, `(processing_status, created_at)`.

`provider_event_key` is `sha256` of the raw body for the whole notification, or a tighter key of `wamid + status + timestamp` when the payload is a single status. The unique constraint is what makes retries safe. Payload JSON is redacted after 90 days; the key and status remain.

#### audit_logs

| Column | Type | Constraints |
| --- | --- | --- |
| id | bigint | PK, identity |
| school_id | uuid | NOT NULL, FK |
| actor_user_id | uuid | NULL for system jobs |
| action | text | NOT NULL |
| entity_type | text | NOT NULL |
| entity_id | uuid | NOT NULL |
| metadata | jsonb | NOT NULL DEFAULT `{}` |
| ip | inet | |
| request_id | text | |
| created_at | timestamptz | NOT NULL |

Indexes: `(school_id, created_at DESC)`, `(school_id, entity_type, entity_id)`.

`metadata` stores ids and field names that changed. It does not store passwords, tokens, or full message bodies. The application database role has `INSERT` and `SELECT` only.

## 10. Roles and permissions

Three staff roles exist. A user has one role. Parents are not users.

Teacher scope means: the teacher has a `teacher_assignments` row for that section, and for marks, for that subject. An admin is not limited to assignments. An accountant has no section scope; fee access is school-wide and nothing else is writable.

Every “No” is enforced in the service. The response for a row outside the caller’s school is not found. The response for a row inside the school but outside the caller’s role or assignment is forbidden.

| Action | Admin | Teacher | Accountant |
| --- | --- | --- | --- |
| Manage users and roles, including staff phone and admission-alert flag | Yes | No | No |
| View audit log | Yes | No | No |
| Register WhatsApp templates | Yes | No | No |
| View and edit students and guardians | Yes | View assigned sections | View |
| Import students from Excel or CSV | Yes | No | No |
| Manage sections, subjects, enrollments | Yes | No | No |
| Manage teacher assignments | Yes | No | No |
| Take attendance | Yes | Assigned sections | No |
| View attendance | Yes | Assigned sections | No |
| Send an absence alert | Yes | Assigned sections | No |
| Create a school-wide notice | Yes | No | No |
| Create a notice for assigned sections | Yes | Yes | No |
| Create a homework notice | Yes | Assigned sections | No |
| Send a fee reminder | Yes | No | Yes |
| View notice delivery for own sends | Yes | Own notices | Fee reminders |
| Manage exams and enter marks | Yes | Assigned subjects | No |
| Publish or unpublish results | Yes | No | No |
| View results | Yes | Assigned subjects | No |
| Notify parents of results | Yes | No | No |
| Manage fee plans and invoices | Yes | No | Yes |
| Record or void payments | Yes | No | Yes |
| View admission inquiries | Yes | No | View |
| Configure the Admission Assistant and FAQ content | Yes | No | No |
| View admission conversations | Yes | No | View |
| Reply to or close an inquiry | Yes | No | No |
| Convert an inquiry to a student | Yes | No | No |
| View and mark staff notifications | Yes | No | No |
| View message log for the school | Yes | No | No |

A suspended school rejects staff API calls. Suspension is an operational database change plus refresh-token revocation. The first release has no cross-school operator API.

## 11. API

Base path: `/api/v1`. The webhook is unversioned at `/webhooks/whatsapp` so the Meta app configuration stays stable.

Conventions:

- Tenant comes from the cookie, not the URL.
- Lists use `limit` (default 50, max 100) and `offset`.
- Errors use one JSON shape: `error.code`, `error.message`, `error.request_id`. Codes: `unauthorized`, `forbidden`, `not_found`, `validation_error`, `conflict`, `rate_limited`, `internal_error`.
- Writes that change parent-visible or financial state insert an audit row in the same transaction.
- Successful creates return the resource. A repeated send with the same idempotency key returns the existing resource with 200.

### Auth

| Method | Path | Who | Behavior |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/login` | Public | Email and password. Sets access and refresh cookies. |
| POST | `/api/v1/auth/refresh` | Refresh cookie | Rotates the refresh token. |
| POST | `/api/v1/auth/logout` | Staff | Revokes the refresh token. |
| GET | `/api/v1/auth/me` | Staff | Current user, role, school. |
| POST | `/api/v1/users` | Admin | Create a user in this school. Body may include `staff_phone_e164` and `alert_on_admission`. |
| GET | `/api/v1/users` | Admin | List users. |
| PATCH | `/api/v1/users/{user_id}` | Admin | Update name, role, active flag, `staff_phone_e164`, or `alert_on_admission`. Deactivation revokes refresh tokens. `alert_on_admission` true requires `staff_phone_e164`. |

### Students

| Method | Path | Who |
| --- | --- | --- |
| GET, POST | `/api/v1/students` | GET: admin, accountant, assigned teacher. POST: admin |
| POST | `/api/v1/students/import` | Admin only |
| GET, PATCH | `/api/v1/students/{student_id}` | Same split as list and create |
| GET, POST | `/api/v1/students/{student_id}/guardians` | GET: student readers. POST: admin |
| PATCH | `/api/v1/guardians/{guardian_id}` | Admin |
| GET, POST | `/api/v1/sections` | GET: staff. POST: admin |
| PATCH | `/api/v1/sections/{section_id}` | Admin |
| GET | `/api/v1/sections/{section_id}/students` | Admin, accountant, assigned teacher |
| POST | `/api/v1/sections/{section_id}/enrollments` | Admin |
| GET, POST | `/api/v1/subjects` | GET: staff. POST: admin |
| POST | `/api/v1/teacher-assignments` | Admin |
| DELETE | `/api/v1/teacher-assignments/{assignment_id}` | Admin |

`POST /api/v1/students/import` accepts a multipart Excel (`.xlsx`) or CSV file. Required columns are `admission_no`, `first_name`, `last_name`, `guardian_full_name`, `guardian_phone_e164`, `guardian_relationship`, `academic_year`, `grade_label`, and `section_name`. Optional columns are `date_of_birth` and `gender`. The response is a validation report: accepted row count, rejected row count, and one error list per rejected row (missing field, invalid phone, unknown section, or duplicate `admission_no` in the file). `dry_run=true` as a query or form field runs validation and returns the report without writing students, guardians, or enrollments. A commit run matches on `(school_id, admission_no)`: a new admission number inserts the student, primary guardian, and open enrollment; an existing admission number updates those same fields. A second run of the same file does not insert a duplicate student. Valid rows commit when `dry_run` is false; rejected rows stay in the report. The import writes an audit row.

### Notices

| Method | Path | Who | Behavior |
| --- | --- | --- | --- |
| POST | `/api/v1/notices` | Admin, teacher | Create a draft. Body includes `notice_type` (`general` or `homework`). Teachers may only target assigned sections. |
| GET | `/api/v1/notices` | Admin, teacher | Teachers see notices they created. Optional filter `notice_type`. |
| GET | `/api/v1/notices/{notice_id}` | Admin or creator | |
| POST | `/api/v1/notices/{notice_id}/send` | Admin or creator | Expands primary guardians, inserts outbound rows, enqueues after commit. Second call returns the current notice. |
| GET | `/api/v1/notices/{notice_id}/delivery` | Admin or creator | Counts by outbound status. |

### Attendance

| Method | Path | Who |
| --- | --- | --- |
| POST | `/api/v1/attendance/sessions` | Admin, assigned teacher. Body includes section, date, and marks. Unique on section and date. |
| GET | `/api/v1/attendance/sessions` | Admin, assigned teacher. Filters: `section_id`, `session_date`. |
| PUT | `/api/v1/attendance/sessions/{session_id}/marks` | Admin, assigned teacher |
| GET | `/api/v1/students/{student_id}/attendance` | Admin, assigned teacher |
| POST | `/api/v1/attendance/sessions/{session_id}/notify-absences` | Admin, assigned teacher. Enqueues one outbound per absent student. |

### Exams and results

| Method | Path | Who |
| --- | --- | --- |
| GET, POST | `/api/v1/exams` | GET: admin, assigned teacher. POST: admin |
| GET, PATCH | `/api/v1/exams/{exam_id}` | Admin |
| POST | `/api/v1/exams/{exam_id}/subjects` | Admin. Body includes `subject_id`, `max_marks`, optional `exam_date`, and optional `syllabus`. |
| PATCH | `/api/v1/exams/{exam_id}/subjects/{exam_subject_id}` | Admin. Updates `max_marks`, `exam_date`, or `syllabus`. |
| PUT | `/api/v1/exams/{exam_id}/scores` | Admin, teacher assigned to that subject |
| GET | `/api/v1/exams/{exam_id}/scores` | Admin, assigned teacher |
| POST | `/api/v1/exams/{exam_id}/publish` | Admin |
| POST | `/api/v1/exams/{exam_id}/unpublish` | Admin |
| GET | `/api/v1/students/{student_id}/results` | Admin, teacher assigned to the student’s section |
| POST | `/api/v1/exams/{exam_id}/notify-parents` | Admin. Allowed only while published. Enqueues one `result_published` message per student to the primary guardian. The parent-facing fields are specified in section 12.8. |

### Fees

| Method | Path | Who |
| --- | --- | --- |
| GET, POST | `/api/v1/fee-plans` | Admin, accountant |
| POST | `/api/v1/fee-plans/{fee_plan_id}/items` | Admin, accountant |
| POST | `/api/v1/invoices` | Admin, accountant. Generates invoices for a section or a student list. |
| GET | `/api/v1/invoices` | Admin, accountant |
| GET | `/api/v1/invoices/{invoice_id}` | Admin, accountant |
| POST | `/api/v1/invoices/{invoice_id}/payments` | Admin, accountant |
| POST | `/api/v1/invoices/{invoice_id}/void` | Admin, accountant. Rejected when a payment exists. |
| POST | `/api/v1/invoices/{invoice_id}/remind` | Admin, accountant. Template send through messaging. Uses the same `reminder_stage` idempotency key as the Beat fee reminder for the stage whose date is today in the school timezone. Rejected when the invoice is `paid` or `void`, when `reminders_sent` is already 4, or when today is not one of the four reminder dates. |

### Admissions

| Method | Path | Who |
| --- | --- | --- |
| GET | `/api/v1/admissions/inquiries` | Admin. Accountant may GET. |
| GET | `/api/v1/admissions/inquiries/{inquiry_id}` | Admin. Accountant may GET. |
| PATCH | `/api/v1/admissions/inquiries/{inquiry_id}` | Admin. Status and extracted fields. |
| POST | `/api/v1/admissions/inquiries/{inquiry_id}/reply` | Admin. Enqueues a reply. Messaging picks session or template. |
| POST | `/api/v1/admissions/inquiries/{inquiry_id}/convert` | Admin. Creates the student, guardian, and enrollment, then sets `converted`. |
| GET | `/api/v1/admissions/assistant` | Admin. Returns settings, including `form_url` and `enabled`. |
| PUT | `/api/v1/admissions/assistant` | Admin. Saves settings. Enabling requires `form_url`. |
| GET | `/api/v1/admissions/faqs` | Admin. Optional filter `topic`. |
| POST | `/api/v1/admissions/faqs` | Admin. Creates a FAQ row for one topic. |
| PATCH | `/api/v1/admissions/faqs/{faq_id}` | Admin. Updates question, answer, topic, order, or active flag. |
| GET | `/api/v1/admissions/conversations` | Admin. Accountant may GET. Filter by `state`. |
| GET | `/api/v1/admissions/conversations/{conversation_id}` | Admin. Accountant may GET. |
| GET | `/api/v1/staff-notifications` | Admin. Unread first. |
| POST | `/api/v1/staff-notifications/{notification_id}/read` | Admin. Sets `read_at`. A second call returns the same row. |

### Messaging

| Method | Path | Who | Behavior |
| --- | --- | --- | --- |
| GET | `/webhooks/whatsapp` | Meta | Subscription challenge. Checks `hub.verify_token`. |
| POST | `/webhooks/whatsapp` | Meta | Signature, idempotent inbox insert as `pending`, enqueue `process_webhook_event`, 200. The handler does not apply the event. |
| GET | `/api/v1/message-templates` | Admin | |
| POST | `/api/v1/message-templates` | Admin | Registers an already approved template name and intent. |
| GET | `/api/v1/messages` | Admin | Filters: `source_module`, `source_id`, `status`. |

There is no `/api/v1/messages` POST. Staff cannot submit an arbitrary WhatsApp payload.

### Operations

| Method | Path | Who |
| --- | --- | --- |
| GET | `/health/live` | Public, no body data |
| GET | `/health/ready` | Public. Checks PostgreSQL and Redis. |
| GET | `/api/v1/audit-logs` | Admin |

Login is rate-limited per IP and per email. The webhook is not rate-limited in a way that would drop Meta retries. Staff APIs have a generous per-user limit.

## 12. Messaging behavior

### 12.1 Send path

1. The domain service validates permission and builds one `EnqueueCommand` per recipient.
2. Messaging, in the same database transaction, inserts `outbound_messages` with status `queued`. A unique `(school_id, idempotency_key)` conflict returns the existing row.
3. Template intent is stored. The session-or-template decision is made at send time, because the 24-hour window may open or close while the row waits.
4. After commit, the API enqueues Celery task `send_outbound_message(outbound_id)`.
5. The worker takes a row lock. It returns immediately when status is `sent`, `delivered`, `read`, `failed`, or `cancelled`, and when `provider_message_id` is already set.
6. It sets `sending` and `locked_at`, commits, then calls the provider with `biz_opaque_callback_data` set to the outbound id.
7. On success it stores `provider_message_id` and sets `sent`.
8. On a transient error (timeout, 429, 5xx) it sets `retry_wait`, increments `attempt_count`, and sets `next_retry_at` with exponential backoff capped at 30 minutes. After 8 attempts it sets `failed`.
9. On a permanent error (rejected template, invalid number, missing opt-in, outside the window with no approved template) it sets `failed` and does not retry.
10. Beat enqueues rows in `queued` or `retry_wait` whose `next_retry_at` is due and whose `provider_message_id` is null.

A row stuck in `sending` for more than 5 minutes is treated as a lost response. The reconciler waits for a webhook whose callback data equals the outbound id. If none has arrived and there is still no provider message id, it may send once more under the same row lock. It never inserts a new row.

### 12.2 Webhook path

1. Read the raw body.
2. Reject a bad or missing signature with 401 and no insert.
3. Resolve `phone_number_id` to a school.
4. Insert `webhook_events` with `processing_status = pending`. On a unique conflict, return 200.
5. Commit, enqueue Celery task `process_webhook_event(event_id)`, then return 200. The HTTP handler does not apply the event. Meta must not time out because domain work is slow.
6. If enqueue fails after commit, the row stays `pending`. The Beat sweep enqueues it again.
7. The worker locks the event. A row already `processed` or `ignored` returns without side effects.
8. Apply the event: upsert `wa_contacts.last_inbound_at` for inbound messages; on the first inbound message for that school and WhatsApp id, set `wa_contacts.whatsapp_opt_in_at` and `opt_in_source = inbound_message`; insert `inbound_messages` on `provider_message_id`; emit `InboundMessageReceived`. For statuses, update the outbound row only when the provider message id matches, or when the id was empty and callback data matches the outbound id. That second case fills in `provider_message_id` and stops retries.
9. Status order is `sent`, then `delivered`, then `read`. A late `sent` does not overwrite `read`. `failed` is applied when it matches the current provider message id.
10. Mark the event `processed`, or `ignored` when the phone number id matches no school, and set `processed_at`. A crash before that mark leaves the event `pending`, and a later run applies it again. Apply steps are idempotent.

### 12.3 Window and templates

| Situation | Mode |
| --- | --- |
| Parent messaged this school number within the last 24 hours | Session text is allowed |
| No inbound message in 24 hours, approved template exists, and the recipient has opted in | Template |
| Outside the window, template missing or opt-in missing | Outbound `failed`, no session fallback |

School-initiated sends to an enrolled guardian require `guardians.whatsapp_opt_in_at`. Admission Assistant sends and staff admission replies require `wa_contacts.whatsapp_opt_in_at`, which the first inbound message records. A `staff_alert` send requires the recipient user’s `staff_phone_e164` and `alert_on_admission`. Staff alerts are school-initiated. Outside the 24-hour window they use the approved `staff_alert` template. A missing approved `staff_alert` template fails that outbound row.

Intents that use templates: `notice`, `homework`, `attendance_absent`, `fee_due`, `exam_reminder`, `result_published`, `admission_followup`, `admission_form`, `staff_alert`. A homework notice uses the `homework` template outside the window. An Admission Assistant reply to a message that just arrived uses session text because the window is open.

### 12.4 Sequence: staff sends a notice

```mermaid
sequenceDiagram
  actor Staff
  participant Web as Next.js
  participant Notices as Notices module
  participant Msg as Messaging module
  participant Db as PostgreSQL
  participant Queue as Redis
  participant Worker as Celery worker
  participant Wa as WhatsApp Cloud API

  Staff->>Web: Write notice and choose audience
  Web->>Notices: POST /api/v1/notices then POST /send
  Notices->>Notices: Check role and teacher section scope
  Notices->>Db: Insert notice, audiences, audit
  Notices->>Msg: enqueue one command per primary guardian
  Msg->>Db: Insert outbound rows status queued
  Note over Notices,Db: One transaction. Unique idempotency key per guardian
  Notices->>Queue: After commit, task per outbound id
  Notices-->>Web: Notice accepted

  Worker->>Msg: send_outbound_message
  Msg->>Db: Lock row. Exit if provider id already set
  Msg->>Msg: Outside 24h window, select approved template
  alt Transient provider error
    Msg->>Db: status retry_wait, same row, attempt plus one
    Note over Worker: Beat enqueues that same outbound id later
  else Provider accepts
    Msg->>Wa: Send template or session with callback data
    Wa-->>Msg: provider message id
    Msg->>Db: status sent, store provider message id
  end

  Wa->>Msg: POST /webhooks/whatsapp status
  Msg->>Msg: Verify HMAC on raw body
  alt Duplicate event key
    Msg->>Db: Unique conflict, no status change
    Msg-->>Wa: 200
  else New event
    Msg->>Db: Insert webhook event status pending
    Msg->>Queue: process_webhook_event
    Msg-->>Wa: 200
    Worker->>Msg: process_webhook_event
    Msg->>Db: Advance outbound status and mark event processed
  end

  Web->>Notices: GET /notices/{id}/delivery
  Notices->>Msg: Read outbound rows by source
  Notices-->>Web: Sent, delivered, read, failed counts
```

### 12.5 Admission Assistant

The Admission Assistant is a conversation in the admissions module. It is not a separate service and it does not call WhatsApp. School staff configure FAQ answers for fees, classes, facilities, and the admission process, plus the admission form link. The assistant answers only from that content.

In `awaiting_topic` the assistant replies with the welcome text and this numbered menu:

1. Fees
2. Classes
3. Facilities
4. Apply

Conversation states:

| State | What the assistant does | Next state |
| --- | --- | --- |
| `awaiting_topic` | On the first inbound message, and on every later message in this state, applies the matching rules below. A match answers that topic or starts Apply. An unmatched message, including a greeting, sends the welcome text and the numbered menu. | Stays here after a FAQ answer, and repeats the menu. `collecting_guardian_name` when the parent chooses Apply. |
| `collecting_guardian_name` | Asks for the guardian name and stores a non-empty reply | `collecting_student_name` |
| `collecting_student_name` | Asks for the student name and stores a non-empty reply | `collecting_grade` |
| `collecting_grade` | Asks for the grade and stores a non-empty reply | `collecting_phone` |
| `collecting_phone` | Asks for the phone and stores it | `form_sent` |
| `form_sent` | Creates the inquiry, sends the form link, notifies staff in-app, and enqueues `staff_alert` messages | `completed` |
| `completed` | Collection is finished. A later parent message appends to the open inquiry for staff. | `completed` |
| `handed_off` | Staff took over the conversation with a reply. The assistant stops prompting. | `handed_off` |

Matching rules, applied only in `awaiting_topic`:

1. Normalize the inbound text: trim, Unicode case-fold, strip leading and trailing punctuation, and collapse internal whitespace to one space.
2. A normalized message that is exactly `1`, `2`, `3`, or `4` selects that menu item. `1` is Fees, `2` is Classes, `3` is Facilities, `4` is Apply.
3. Otherwise match English keywords on the whole normalized message, or on a message that is only that keyword plus a short polite prefix or suffix from this closed set: `please`, `pls`, `hi`, `hello`, `info`, `information`, `about`, `tell me`, `what is`, `what are`. English keywords: Fees — `fee`, `fees`, `fee structure`; Classes — `class`, `classes`, `grade`, `grades`; Facilities — `facility`, `facilities`; Apply — `apply`, `admission`, `admissions`, `admission process`, `process`, `form`.
4. Otherwise match Roman Urdu keywords on the whole normalized message, or on a message that is only that keyword plus a short polite prefix or suffix from this closed set: `please`, `pls`, `salam`, `assalam`, `batao`, `bataen`, `bataein`, `chahiye`, `kya hai`, `kitni`, `kitna`. Roman Urdu keywords: Fees — `fees`, `fee`, `fess`, `fees ki maloomat`, `fees kitni hai`; Classes — `class`, `classes`, `jamaat`, `jamat`, `classen`; Facilities — `facility`, `facilities`, `sahulat`, `sahulatein`, `sahuliyat`; Apply — `apply`, `dakhla`, `dakhilaa`, `dakhilah`, `admission`, `form`.
5. Number match wins over keywords. If English and Roman Urdu both match the same menu item, that item is used. If two different menu items match, the message is unmatched.
6. An unmatched message in `awaiting_topic` repeats the welcome text and the numbered menu. The assistant does not guess a topic.
7. Matching is exact against the lists above after normalization. The assistant does not use fuzzy search, translation, or a language model.

If the school has no active FAQ row for the requested topic, the assistant says that staff will follow up and creates a staff notification of kind `admission_faq_missing`. It does not invent an answer. FAQ topic `admission_process` is used when the parent chooses Apply only as supporting content; Apply itself starts collection.

Each assistant reply uses idempotency key `conversation:{conversation_id}:inbound:{inbound_message_id}`. The form link uses `conversation:{conversation_id}:form-link`. The staff notification uses the unique key `(school_id, admission_inquiry_ready, inquiry_id)`. Each staff WhatsApp alert uses `staff-alert:{inquiry_id}:user:{user_id}`.

The inquiry created at `form_sent` stores the collected guardian name, student name, grade, and phone, with status `new`. Sending the form link does not promise a seat. Converting the inquiry into a student remains an admin action. The `staff_alert` body names the school, the student name, the grade applied, and that an admission inquiry is ready. It does not include the parent’s full message text.

### 12.6 Sequence: parent sends an admission inquiry

```mermaid
sequenceDiagram
  actor Parent
  participant Wa as WhatsApp Cloud API
  participant Api as Messaging webhook
  participant Db as PostgreSQL
  participant Queue as Redis
  participant Worker as Celery worker
  participant Msg as Messaging module
  participant Adm as Admission Assistant

  Parent->>Wa: First message, for example hi
  Wa->>Api: POST /webhooks/whatsapp
  alt Bad signature
    Api-->>Wa: 401 and no database write
  else Signature valid
    Api->>Db: Insert webhook event status pending
    Api->>Queue: process_webhook_event
    Api-->>Wa: 200
  end

  Worker->>Msg: process_webhook_event
  Msg->>Db: Store inbound message
  Msg->>Db: Set last_inbound_at and record first-message opt-in on wa_contacts
  Msg->>Adm: InboundMessageReceived
  Adm->>Db: Open conversation in awaiting_topic
  Adm->>Msg: enqueue welcome text and numbered menu
  Msg->>Db: Insert outbound row
  Msg->>Db: Mark webhook event processed

  Queue->>Worker: send_outbound_message
  Worker->>Msg: Window is open, send session text
  Msg->>Wa: Graph API send
  Wa-->>Parent: Welcome text and menu 1 Fees, 2 Classes, 3 Facilities, 4 Apply

  Parent->>Wa: 1, or fees, or a Roman Urdu fees keyword
  Note over Adm,Db: Matching rules in section 12.5 select Fees. The assistant reads active FAQ rows for fees.
  Adm->>Msg: enqueue FAQ answer
  Wa-->>Parent: Fees answer from school FAQ

  Parent->>Wa: 4, or apply, or a Roman Urdu apply keyword, then guardian name, student name, grade, phone
  Note over Adm,Db: Each inbound message is stored by the webhook task. The assistant advances one state per message.
  Adm->>Db: Save collected fields and set state form_sent
  Adm->>Db: Create inquiry status new
  Adm->>Msg: enqueue form link
  Adm->>Db: Insert staff notification admission_inquiry_ready
  Adm->>Msg: enqueue staff_alert for each user with alert_on_admission and staff_phone_e164
  Adm->>Db: Set conversation completed
  Queue->>Worker: send_outbound_message
  Worker->>Msg: Send form link
  Msg->>Wa: Graph API send
  Wa-->>Parent: Admission form link
  Worker->>Msg: Send staff_alert template to staff with alert_on_admission and staff_phone_e164
  Msg->>Wa: Graph API send

  Note over Adm,Msg: A staff reply uses POST /reply and sets the conversation to handed_off. Outside the 24-hour window, messaging requires the admission_followup, admission_form, or staff_alert template.
```

### 12.7 Scheduled jobs

Celery Beat owns these schedules. Each job writes through the same idempotency rules as the interactive path. A second run on the same day does not create a second outbound row.

| Job | Schedule | What it does | Idempotency |
| --- | --- | --- | --- |
| Fee due reminders | Every hour at minute 5. Acts for a school when the local hour is 08:00. | Fees module selects invoices in `issued` or `partial` with `reminders_sent` < 4 whose reminder date in the school timezone is today. The four stages are `due_minus_3` (`due_on` minus 3 days), `due` (`due_on`), `due_plus_3` (`due_on` plus 3 days), and `due_plus_7` (`due_on` plus 7 days). A stage is sent only on its calendar date. A missed stage is not sent later. The job enqueues one reminder per primary guardian for that stage, then increments `reminders_sent` in the same transaction as the outbound insert. An invoice receives at most four reminders. | `invoice:{invoice_id}:reminder:{reminder_stage}`. The manual `POST /invoices/{invoice_id}/remind` uses the same key, so a staff reminder and the job for the same stage send once. A unique-key conflict does not increment `reminders_sent` a second time. |
| Exam date reminders | Every hour at minute 10. Acts for a school when the local hour is 08:00. | Exams module selects `exam_subjects` whose `exam_date` is tomorrow and enqueues one reminder per active enrolled student in that exam’s academic year, to the primary guardian. The reminder lists the subject name, `exam_date`, and `syllabus`. | `exam-subject:{exam_subject_id}:date-reminder:{exam_date}:student:{student_id}:to:{e164}` |
| Pending webhook sweep | Every minute | Selects `webhook_events` with `processing_status = pending` and enqueues `process_webhook_event(event_id)`. | The event id is the task argument. The worker skips a row already `processed` or `ignored`. Apply steps use the inbound provider message id and the monotonic status rules. |
| Outbound retry sweep | Every minute | Enqueues `queued` and due `retry_wait` rows whose `provider_message_id` is null. | The outbound row id. A row that already has a provider message id is not sent again. |

Fee and exam reminders are template sends when the 24-hour window is closed. They use intents `fee_due` and `exam_reminder`. Missing opt-in or a missing approved template fails that outbound row and does not fall back to session text.

Beat also keeps the existing token cleanup and webhook-payload redaction jobs. Those jobs do not send WhatsApp messages.

### 12.8 Result published message

`POST /api/v1/exams/{exam_id}/notify-parents` enqueues one `result_published` message per student who has scores for that exam, to the primary guardian. The parent receives these fields in the message text, and as template variables when the send is a template:

- school name
- student full name
- exam name
- academic year
- for each subject with a score: subject name, marks, and max marks
- total marks and total max marks
- the publication date in the school timezone

Marks are in the text. The parent channel is WhatsApp and parents have no staff login, so the message is the delivery of the result. A subject with no score row for that student is omitted. The message does not include other students’ marks, rank, or a class average.

Application logs still omit scores. The staff message log may show the stored body to an admin, as with other outbound messages.

## 13. Security and privacy of student data

Student data covers identity (name, admission number, date of birth), guardian phone numbers, attendance, scores, fee balances, admission messages, and WhatsApp message content.

### Access

- TLS terminates at Nginx. PostgreSQL and Redis are reachable only on the Docker network.
- Passwords are hashed with Argon2id. WhatsApp access tokens and the backup encryption key are secrets, not columns in source control.
- The application database role has no DDL and no `UPDATE` or `DELETE` on `audit_logs`. Alembic uses a separate migration role during deploy.
- Cookies are `Secure`, `HttpOnly`, and `SameSite=Lax`. The access token lifetime is 15 minutes.
- CSRF: cookie-authenticated mutations require a CSRF header that the UI reads from a non-HTTP-only CSRF cookie.
- Cross-tenant access returns `not_found`. In-tenant unauthorized access returns `forbidden`.
- Production JWT keys, database users, and WhatsApp tokens stay on the production VPS. Local and CI use different secrets. A separate staging environment is deferred.

### Data handling

- Logs may include `school_id`, `user_id`, and the last four digits of a phone number. Logs omit message bodies, tokens, passwords, dates of birth, and scores.
- Webhook payloads and message bodies are stored because delivery disputes and inquiries need them. Admin message-log access is the only staff read path for raw message text. Teachers see delivery counts for their notices, not the full messaging log.
- Template sends to an enrolled guardian require `guardians.whatsapp_opt_in_at`. Collecting the guardian phone at enrollment sets that timestamp when the school has collected consent.
- Staff WhatsApp alerts require `users.staff_phone_e164` and `users.alert_on_admission`. An admin setting those fields is the consent record for `staff_alert` sends.
- For an admission inquiry, the first inbound WhatsApp message counts as opt-in. Messaging records `wa_contacts.whatsapp_opt_in_at` and `opt_in_source = inbound_message` on that first message.
- Withdrawal sets `students.status = withdrawn` and keeps invoices and marks for the school’s records.
- A privacy erasure, requested by the school admin for a guardian or former student, anonymizes name, date of birth, and phone on the person and redacts related message bodies. Invoices keep amounts and dates with the student replaced by a non-identifying key when a payment exists, so the ledger stays balanced. The erasure itself is an audit event.
- Backups are encrypted before they leave the VPS. A restore drill uses a copy of the daily dump on a non-production database. Workers in that drill must not use the production WhatsApp token.
- Retention defaults, to be confirmed against the school’s jurisdiction (section 18): webhook payloads 90 days, message bodies one year after the academic year, audit logs for the life of the school account plus one year, fee and payment rows kept for the school’s financial retention period.

### WhatsApp-specific controls

- Signature failure writes nothing, so an attacker cannot fill the inbox.
- The verify token for the GET challenge is a secret.
- Unknown `phone_number_id` values are stored as `ignored` and are not given a school context.
- The worker is the process that sends. A domain bug cannot add a second HTTP client without failing the import-boundary test.

## 14. Logging, monitoring, and error handling

### Logs

Stdout is structured JSON. Nginx and the containers use the Docker JSON log driver. Each request log includes `timestamp`, `level`, `message`, `request_id`, `school_id`, `user_id`, `module`, `path`, `status_code`, and `duration_ms`. Nginx generates `X-Request-Id` when the client did not send one, and the id is copied onto outbound rows and Celery headers.

Worker logs include `task`, `outbound_id`, `school_id`, `attempt_count`, and `status`. They do not include the message body or the access token.

Expected domain failures (`forbidden`, `validation_error`, `conflict`) are info or warning. Unhandled exceptions are error, with a stack trace and the request id, and with the same field redaction.

### Errors

| Source | Behavior |
| --- | --- |
| Staff API, known domain error | 4xx and the error schema. No stack trace in the response. |
| Staff API, unexpected error | 500, `internal_error`, request id. Full detail only in logs. |
| Webhook, bad signature | 401, no insert. |
| Webhook, database unavailable | 500, so Meta retries. |
| Webhook, duplicate or success | 200 after the inbox row commits and, for a new event, `process_webhook_event` is enqueued. The handler does not apply the event. |
| Webhook worker, event already processed | No status change. The task returns. |
| Celery, transient send error | `retry_wait` on the same row. |
| Celery, permanent send error | `failed` on the same row. The staff delivery view shows `last_error` mapped to a short reason. |

User-facing send failures use a small set of reasons: `outside_window`, `template_missing`, `opt_in_missing`, `invalid_recipient`, `provider_rejected`, `retrying`. Raw provider payloads stay in logs accessible to operators, not in the staff toast.

### Monitoring

First-release monitoring fits one VPS:

- External uptime check of `https://<host>/health/live` every minute
- `/health/ready` failure logs an error the uptime check can also hit
- Backup script writes a sentinel file; a cron alerts when the sentinel is older than 26 hours
- Alert on a burst of webhook signature failures, on outbound rows moving to `failed`, on the oldest `queued` row older than 10 minutes, on disk use above 80 percent, and on container restarts

These alerts can be a host script that reads logs and sentinel files. Prometheus and Grafana are a later addition if message volume makes counts hard to see in logs. The events worth counting are already named: `webhook_signature_failed`, `webhook_duplicate`, `outbound_sent`, `outbound_retry`, `outbound_failed`.

## 15. Deployment diagram

Production is a single VPS. Only ports 80 and 443 are open on the host firewall. Port 80 redirects to HTTPS. Containers publish no database ports. Volumes hold PostgreSQL data, uploaded admission files if any are added later, and the backup staging directory. Backups are encrypted and copied off the box. The VPS disk is not the only copy.

```mermaid
flowchart TB
  staff[Staff browser]
  parent[Parent on WhatsApp]
  meta[WhatsApp Cloud API]
  offsite[(Encrypted offsite backup)]

  subgraph vps [VPS host firewall]
    nginx[Nginx port 443]
    cron[Host cron daily pg_dump]
    subgraph compose [Compose project school_prod]
      web[web]
      api[api]
      worker[worker]
      beat[beat]
      pg[(postgres volume)]
      redis[(redis volume)]
    end
  end

  staff -->|HTTPS| nginx
  parent --> meta
  meta -->|Webhook| nginx
  nginx --> web
  nginx --> api
  api --> pg
  api --> redis
  worker --> pg
  worker --> redis
  worker -->|Outbound 443 Graph API| meta
  beat --> redis
  cron --> pg
  cron --> offsite
```

Deploy steps for a release:

1. Build the API image and the web image from the same git revision.
2. Run the production backup script and confirm the sentinel.
3. `docker compose run --rm api alembic upgrade head` using the migration role.
4. Start `api`, then `worker` and `beat`, then `web`.
5. Hit `/health/ready` and a staff login.
6. Migrations follow expand-then-contract. A migration that must break old workers is not shipped while old workers are still running.

A separate staging Compose project is deferred. The first release has local development and this single production VPS. When staging is added later, it must use its own volumes, env file, and tokens, and it must not share a volume or an env file with production.

The first school admin is created with a one-shot bootstrap command against an empty database. The API does not create a default admin on every startup.

## 16. Environments, backup, and restore

First-release environments are local and production. Staging is deferred.

| Concern | Local | Production |
| --- | --- | --- |
| Where | Developer machine | Single VPS, Compose project and volumes |
| TLS | Optional local certificate | Public certificate |
| Data | Seed data | Real student data |
| WhatsApp | `fake.py` provider | Live per-school token |
| Logs | Debug | Info |
| Backups | Off | Daily `pg_dump`, encrypted offsite copy, kept 30 days |
| Deploy | `docker compose up` | Manual approval after pull-request checks |
| Secrets | `.env.local` | Production env file |

Targets for production in the first release: recovery point of up to 24 hours, the last successful daily `pg_dump`, and recovery time of about 4 hours for a single VPS rebuild. WAL archiving, and the shorter recovery point it would allow, are deferred. Redis has no backup. After a Redis loss, Beat re-queues `queued` and `retry_wait` rows and sweeps `pending` webhook events.

### Backup

- Schedule `pg_dump` in custom format once a day at a quiet hour via host cron, not via Celery.
- Encrypt the dump before upload. Keep the encryption key off the VPS, with the operator.
- Copy the encrypted dump off the VPS. The VPS disk is not the only copy.
- Include a `SELECT version_num FROM alembic_version` in the backup log.
- The script’s non-zero exit must be visible. A silent cron is a failed backup design.
- Admission file volumes, if introduced, are in the same encrypted offsite copy. The database remains the system of record for every fact that is not a file.
- WAL archiving is deferred. The first release does not depend on continuous WAL copies.

### Restore

Production incident:

1. Stop `api`, `worker`, and `beat` so nothing writes during the restore.
2. Record the current Alembic version and choose the daily dump to restore. Changes after that dump are outside the first-release recovery point.
3. Restore the `pg_dump` onto a new data volume.
4. Start PostgreSQL only. Check school count, the latest payment, and `alembic_version`.
5. Deploy the application revision that matches that migration version. Run forward migrations only after the restored database is up and the app revision is the one you intend to run.
6. Start `api`, then workers.
7. Rows left in `sending` or `retry_wait` retry through the state machine. Rows with a provider message id are not sent again. Pending webhook events are swept and applied idempotently.
8. Smoke-test login, one student read, and a signed webhook fixture.

Restore drill, once per term:

1. Restore a production dump into an empty local or temporary database. Do not restore onto the production volume.
2. Replace names, emails, phones, message bodies, and tokens before any worker starts.
3. Start workers only with the fake WhatsApp provider, never the production token.
4. Record how long the restore took and file it with the drill notes.

A drill does not point a worker at the production database.

## 17. Testing strategy and CI/CD

### Tests

| Layer | What it proves |
| --- | --- |
| Unit | 24-hour policy, template selection, status monotonicity, permission decisions, invoice balance, fee reminder stages and the four-reminder cap, Admission Assistant menu matching, teacher scope |
| Architecture | AST scan fails if `graph.facebook.com` or the WhatsApp provider is imported outside `modules/messaging/providers` |
| Integration | API plus PostgreSQL. Cross-school reads return not found. Composite foreign keys reject a mismatched `school_id`, including `created_by`, `taken_by`, `entered_by`, and `received_by`. Webhook fixtures: bad signature, first delivery, duplicate delivery, status going to `read`, lost-response healed by callback data. The HTTP handler leaves the event `pending`; the Celery task applies it. A second task run does not apply it twice. Admission Assistant states, numbered-menu matching, FAQ answers, form-link send, the staff notification, and `staff_alert` enqueue are covered with the fake provider. Student import dry-run, validation report, and idempotent re-run are covered. Exam date reminders include subject, date, and syllabus. Result notify includes marks in the parent message. |
| Send safety | Two workers racing on one outbound id produce one provider call. The fake provider records calls. A retry after timeout does not create a second row. |
| Permission matrix | One parameterized test per row in section 10 |
| Web UI | Playwright on the staff app against the fake provider: login, create and send a notice, create and send a homework notice, mark attendance, record a payment, configure an admission FAQ, open an inquiry, import students as admin |
| Migration | Alembic upgrade on an empty database and on a copy of the previous revision |

CI does not call Meta. The fake provider is the default under the test settings.

### Pipeline

Pull request:

1. Web: lint, typecheck, unit tests.
2. API: lint, unit tests, integration tests, architecture import test.
3. Build both images. Do not push them to production.

Main branch, after the pull request checks pass:

1. Push images tagged with the git revision.
2. A staging deploy is deferred. The first release does not promote through a staging environment.

Production:

1. Manual approval.
2. Backup, then migrate, then roll the containers, as in section 15.
3. Watch error logs and the oldest queued message for 30 minutes.

A failed migration stops the deploy. Workers of the previous revision stay up until the new revision is ready, which is safe only while migrations are backward compatible. Breaking migrations are two releases: expand, then switch code, then contract.

Production deploy credentials are available only to the protected production job. Staging deploy secrets are not part of the first release.

## 18. Open questions

1. **Do the pilot schools already have a WhatsApp Business number and approved utility templates?** The design assumes one number per school under one Meta app. A school without a number cannot go live on that model.
2. **Which privacy law sets retention?** Section 13 uses working defaults. The legal retention for fees, marks, and audit logs needs an answer before production data exists.
3. **When should WAL archiving and a separate staging environment be added?** The first release defers both. It runs on one VPS with a daily `pg_dump` and an offsite copy. The open item is the trigger for adding them, such as a second school or a recovery-point requirement shorter than 24 hours.
4. **Will any staff member work at two schools?** Email is globally unique and a user has one `school_id`. A yes would change login.
5. **Are fee reminders and result messages acceptable as WhatsApp utility templates in the school’s Meta business category?** If Meta classifies them as marketing, opt-in and template wording change.
6. **What languages must templates support on day one?** The template table allows a language per intent. The product needs the list before template submission.
7. **Who may unpublish results after parents have already been notified?** The data model allows an admin to unpublish. Whether parents are told about a correction is a product rule.
8. **Do admission inquiries need file uploads (report cards, IDs) in the first release?** If yes, add an object-storage port and include that bucket in the backup. The database design above does not store files.
9. **Is a payment gateway required in the first year?** Manual payments are the current decision. A gateway would be a fees-module change and a webhook of its own, still not a WhatsApp client.
10. **When should PostgreSQL row-level security be added?** It is the planned second isolation layer. It should wait until repository methods all take `school_id` and the integration tests cover cross-tenant access.
11. **What scale ends the single worker?** The split is already process-based: add workers when the oldest queued message stays above 10 minutes. Splitting the monolith into services is not indicated by that signal alone.
12. **Is a platform operator UI required?** Suspension and the first admin are operational tasks. A cross-school admin UI would be a new role with a different trust model and is not in this design.
