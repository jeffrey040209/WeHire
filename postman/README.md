# WeHire Postman collection

Import `postman/WeHire_collection.json` using **Postman → Import → Files**.

## Before testing

1. Start PostgreSQL. From `backend/`, run `uv sync --locked` and
   `uv run --locked alembic upgrade head` against your designated development DB.
   Never reset an existing database. If it already has the earlier UUID schema,
   see the root README migration note before proceeding.
2. Complete the one-time administrator setup at `/setup` and manage accounts,
   vacancy records, staff assignments and applications through `/admin`. See the
   root README for the private setup-key configuration. There are no default
   accounts or public staff registration APIs. Candidates can self-register at
   `/sign-up` or use `POST /auth/register`.
3. Run `uv run --locked uvicorn app.main:app --reload --port 8012 --no-proxy-headers`.
4. For local HTTP, root `.env` needs `AUTH_COOKIE_SECURE=false` and
   `CORS_ORIGINS=["http://localhost:3012"]`. The frontend need not be running.

## Variables

The collection contains blank credential/ID placeholders. Use private Postman
environment values (mark passwords sensitive) to override them. Do not commit or
share an export containing real credentials or populated session cookies.

| Variable | Value to supply |
| --- | --- |
| `base_url` | Defaults to `http://localhost:8012`; no trailing slash. |
| `origin` | Defaults to `http://localhost:3012`; match CORS_ORIGINS exactly. |
| `staff_email`, `staff_password` | Existing HR/hiring-manager account and its original password, not the stored hash. |
| `candidate_email`, `candidate_password` | Separate existing candidate account and original password. |
| `staff_application_id` | Existing application under a vacancy assigned to that staff member. |
| `staff_unassigned_application_id` | Existing application under a vacancy not assigned to that staff member. |
| `candidate_application_id` | Application owned by the candidate account. |
| `other_candidate_application_id` | Existing application owned by another candidate, ideally in the same vacancy. |

IDs must be positive integers. Missing credentials or IDs cause the corresponding
request to be skipped with a setup message; populate them before running a full
folder. A 404 for a nonexistent record alone does not prove ownership isolation.

## Run order and session handling

Run `Public`, then `Staff`, then
`Candidate`. Each role flow starts with login and ends with logout and
an expected 401. You can also send requests manually in the same order.

Postman's cookie jar must stay enabled for role flows. Login receives an HttpOnly
`wehire_session` cookie; no bearer token or manual Cookie header is needed. Use
`localhost` consistently instead of mixing it with `127.0.0.1`. Login and logout
send an explicit Origin header. Logout's asynchronous pre-request script obtains
the current CSRF token and inserts X-CSRF-Token without persisting it in variables.
The standalone CSRF request is available for inspection.

Tests assert expected status codes and selected response fields. Intentional
401/403/404 responses pass their corresponding tests. A 429 means the real login
throttle has been reached: wait for Retry-After instead of resetting counters or
looping login attempts. Defaults allow five attempts per account per five minutes.

The collection covers health, login/logout, current identity, CSRF, staff vacancy
access, staff application access and all three candidate access capabilities.
Candidate requests currently acknowledge permission only; file uploads, screening,
DISC interpretation and clarification submission are future APIs. Cookie handling
in Postman does not establish browser SameSite/CORS behaviour.


## Setup and administration

`Setup` and `Admin` folders cover the new management APIs. Configure private
`admin_email`/`admin_password` and log in using **Admin Login**. Read-only lists
and summary can then be sent normally. Only explicitly authorised administrators
can use these endpoints; HR/hiring-manager roles alone do not grant this access.

Writes are intentionally skipped unless `allow_admin_changes=true`. Send them
one at a time after reviewing target variables (`admin_user_id`,
`admin_vacancy_id`, `admin_assignment_id`, `admin_application_id`, `admin_role`).
For JSON writes, set `admin_request_body` privately to the desired JSON object;
each request's displayed Body documents the shape. The pre-request script
serialises this object safely. Logout and admin writes obtain CSRF automatically.

**First Admin** uses private `setup_token`, `admin_email`, `admin_password` values
and is only for initial setup. Do not run it after browser setup has completed.
Never share a populated export. Use a development/test database for mutation
checks; DELETE archives rows and last-administrator protection still applies.
Reset `allow_admin_changes=false` when done. Do not blindly run the entire Admin
folder: later actions may revoke access or archive the target of earlier actions.


## Candidate registration

The `Registration` folder tests candidate-only signup. Set private
`registration_email` and `registration_password` values, then set
`allow_registration=true` to enable these requests. They are skipped by default
because a successful signup creates a real candidate account. The backend expects
the original password, not its stored hash. Review the target environment first.

`Register` and `Repeat` both expect the same generic `202` acknowledgement. The
other requests check invalid passwords, forbidden role/admin fields and the
absence of a public staff signup endpoint. No ID or session cookie is returned;
sign in separately using the candidate flow. Use Candidate Vacancies to browse an approved role and self-apply before testing application permissions; Apply saves the owned application ID for resume requests.

Registration has separate email/IP limits (default 3 per email and 10 per IP per
hour). Wait for Retry-After on 429 rather than resetting counters. Email syntax
validation is implemented; email verification is planned and no email is sent.
Reset `allow_registration=false` when done, and never export populated passwords.


## Role briefs and scorecard review (revised Step 4)

The **Vacancies** folder covers list, create, detail/review, **Save Brief**, approval,
draft discard/recreation and archive. It signs in using `staff_email`/`staff_password`.

- Public create/update bodies contain role details only. Update also needs `revision`.
  `criteria`, `mandatory_rules`, policies, owners and approval fields are rejected.
- No scorecard entry is required to save a brief. AI generation/revision/application endpoints are in the AI Scorecards folder.
- Detail returns `role_brief_errors`, `scorecard_errors`, `scorecard_state` and
  `scorecard_generation_available=true`. Saving is independent of final approval readiness.
- **Approval Pending** expects 422 for a newly created role-only draft with an assigned HR session.
  Existing complete saved scorecards still support HR approval; managers cannot approve.
- Changed role details soft-delete only the draft scorecard's items; approved versions stay unchanged.
- Set `allow_vacancy_changes=true` only for reviewed development/test writes. Writes fetch CSRF automatically.
- `vacancy_id` is the stable vacancy ID; `version_id` is the configuration row ID.
  Successful writes refresh them and `draft_revision`. Stale revisions return 409.
- A full opted-in run creates/saves a brief, confirms approval is blocked, discards/recreates its
  draft, then archives it. Default runs skip writes; review IDs before sending individual requests.
- No API in this folder generates AI content, runs screening or affects DISC scores.


## Background jobs (Step 6)

Use **Jobs → Staff Login → Enqueue → Replay → Status → Logout**. On the server,
enable `DEMO_JOBS_ENABLED=true` with `APP_ENV=development` and start the migrated worker.
Set Postman's `allow_job_changes=true`, an assigned `vacancy_id` and a new
`job_request_key`. Enqueue stores numeric `job_id`; Replay uses the same key/body.
Poll Status until terminal. The example transiently fails once before returning 42.

Default collection runs skip writes. The demo is staff-only, including for jobs linked
to candidate applications. Changing a payload with a reused key returns 409; no arbitrary
task types, owners, status fields, commands or URLs are accepted. Audit references and
safe failure codes are returned only to authorised staff. This is queue infrastructure,
not AI generation or candidate tracking.

## AI Scorecards (Step 7)

Sign in as assigned staff. Set `vacancy_id`, configuration `version_id`, current `revision`,
and a stable `scorecard_request_key`. Enable `allow_ai_scorecard_changes=true` only for intended
writes. Generate returns a background job, not a completed scorecard. Poll Proposals or Status;
read the proposal and review notes. Revise requires the completed `scorecard_job_id`, an instruction
and a NEW request key. Apply only after review; it updates `revision`. Existing HR Approve remains
a separate action. Never store Alibaba credentials in Postman; configure the private server `.env`.
Model calls can incur charges. Default collection runs skip AI writes.

## LLM accounting

Jobs → Status and AI Scorecards → Status now return `llm_calls` and `llm_usage`.
Each provider request, repair and retry has its own call row. Totals sum only reported usage;
unknown values remain null. Only input_tokens, output_tokens and total_tokens are tracked.
Historical jobs may show `no_calls_recorded`. Access remains assigned-staff-only. No new
variables or endpoints are required; the status requests also validate the accounting response.

## Resume submission (Step 8)

The **Resumes** folder uses a candidate account and an owned application created/reused through Candidate Vacancies → Apply. Set `resume_application_id`; choose a local PDF/DOCX in
Upload Resume → Body → file and enable `allow_resume_uploads=true`. Use `resume_request_key`
consistently for retrying the SAME file/name. Upload returns `resume_document_id`; list/download
requests are private. Staff Resumes/Staff Download require assigned staff login. Vacancy browsing is authenticated; applying creates/reuses ownership. Uploading does not trigger extraction or screening. Reset write opt-in
after testing. Never commit real resumes, local file paths or populated credentials.

Resume Text and Staff Text return readable PDF/DOCX text through the same ownership/assignment
checks. The API no longer returns/stores resume hashes. Retry keys are stored plainly and the
server compares file bytes and submitted names directly. Scanned PDFs are flagged `needs_ocr`;
text-preview failures do not discard validated original files.


## Resume evidence (Step 9)

Sign in as assigned staff (the Resumes folder includes Staff Login). Set `resume_application_id` and `resume_document_id` to an authorised latest résumé. The Resume evidence folder contains enqueue, history, status and evidence requests. Set `allow_extraction_jobs=true` only when ready to enqueue; `extraction_request_key` must remain stable for a retry and change for a new extraction. The enqueue pre-request script fetches the current CSRF token without exporting it. Save the returned `extraction_job_id`, then poll status until succeeded/failed. Evidence includes actual PDF page or DOCX structural references and quotations; it remains internal. Candidate sessions cannot access these endpoints. No scoring or DISC processing runs.


## Candidate vacancies

Sign in as a candidate, then run Vacancies and Vacancy to choose an active approved role (`candidate_vacancy_id`). Set `allow_self_application=true` and run Apply; CSRF is fetched automatically and the returned application ID populates `resume_application_id` and `candidate_application_id`. Repeated application reuses ownership; archived applications return 409. All IDs are server-validated; never provide candidate owner IDs. Admin application creation has been removed; review/archive requests remain.
