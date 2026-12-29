# WeHire

WeHire is an agentic AI recruitment platform designed to help HR teams and
hiring managers create vacancies, screen resumes, prioritise applications and
review candidate screening results alongside separate DISC and IQ report records. Specialist
agents coordinate bounded tasks through a shared workflow, while people approve
vacancy configuration and candidate decisions.

The goal is to reduce time spent reading and organising applications, with
source-linked evidence and explanations that recruiters can review.

## Recruitment approval policy

Both **assigned HR and assigned hiring managers** may approve all recruitment
items that require human approval: vacancy configurations, scorecards,
mandatory-rule questionnaires, and future vacancy drafts, salary proposals and
candidate outcomes. Neither role needs a separate HR-only approval step.
Vacancy assignments, validation, immutable approved records and audit history
still apply. AI cannot approve on their behalf. Administrator-only account,
role and permission management remains administrator-only.

**Implemented:** vacancy/scorecard approval and mandatory-questionnaire publication
support both assigned roles. Questionnaire publication requires explicit review confirmation;
the backend checks staff role and vacancy assignment, and records the publishing user.

## Candidate submission and reapplication policy

Candidate inputs are final after their first successful submission **per application and item**:
one resume, one complete mandatory-answer set, and one DISC/IQ submission each (multiple
images can belong to that first assessment submission). Missing items can still be completed.
Exact retries with the original idempotency key return the original receipt; a new key does
not permit replacement. Historical versions remain readable. Staff can still reprocess existing
files; this can invalidate an earlier recommendation and does not let candidates edit inputs.
This policy supersedes older replacement/update examples below.

A candidate can start a separate application to the **same vacancy after six calendar months**
from their latest application creation time (UTC comparison; month-end dates clamp to the last
valid day). Before that time, Apply opens their existing active application without creating
another; archived applications return 409 with the next eligible date. Archived attempts count
toward the wait. New approved configuration versions do not reset the vacancy-level cooldown.
After the cutoff, Apply creates a new application with the latest approved configuration; previous
attempts/files/answers/scores/decisions stay intact. Older attempts cannot accept missing inputs
once a newer attempt exists. Vacancy row locks serialize application and submission requests.
The same apply API remains CSRF protected and uses the authenticated candidate identity.

Deploy the forward migration before restarting the backend/workers:

```bash
# From backend/, against the intended database; never reset existing data.
uv run --locked alembic upgrade head
# Compose alternative from the repository root:
docker compose exec backend uv run --locked alembic upgrade head
```

Migration `0034_application_reapplication` removes the former lifetime candidate/vacancy unique
constraint and adds a lookup index; no historical data is rewritten. Its downgrade refuses to
restore uniqueness when repeat applications exist. No environment changes or backfills are needed.
Resume contexts expose independent `can_submit_assessments` flags and `reapply_available_at`;
submitted mandatory answers return `can_answer=false`. POST apply returns the next eligible date.

### DISC and IQ reuse across roles

Built-in DISC and IQ results describe the candidate, not the role, so a candidate takes each once
per six months. An application with no DISC/IQ result of its own reuses the candidate's latest
built-in result from another vacancy's live application, submitted on or after six calendar months
before this application was created (results taken later, on a parallel application, also count).
Reuse is computed at read time, so no rows are copied and existing per-application results stay
as they are; an application's own result (including an archived one) always wins. A reapplication
to the same vacancy never reuses, so it keeps its fresh attempt, and an archived source application
is not reused. Legacy screenshot uploads are never reused.

While a reused result applies, `can_submit_assessments` and the questionnaire/test `can_submit`
are false, and draft, start and submit return 409 (`Your DISC result from <date> already counts
for this application.`). Views, completion and the staff/candidate assessment results show the
reused result with `"reused": true`, its original `submitted_at` and the viewed application's id.
DISC commentary is general (built from scores only, never the vacancy), so it is shown as is; a
commentary request from the reusing application is queued on the application the result came from.

## Current implementation

This repository currently contains the **development scaffold, PostgreSQL foundation, custom authentication/access controls and role-brief entry, scorecard review/approval foundations and PostgreSQL background jobs/auditing**:

- FastAPI backend with environment-based settings, CORS and a tested health endpoint.
- Next.js frontend with TypeScript, Tailwind CSS and the App Router.
- Environment examples and local development configuration.
- Development Docker Compose stack for PostgreSQL, FastAPI and Next.js, with readiness checks, source reload and persistent database storage.
- Lazy PostgreSQL connection/session management, shared SQLAlchemy models and
  Alembic baseline plus identity/access migrations.
- WeHire-managed email/password login, plain SHA-256 password hashes (explicit project choice), revocable opaque
  sessions, CSRF checks and database-backed login throttling.
- Candidate self-registration with a server-assigned candidate role and a protected
  account-confirmation page; email verification remains planned.
- PostgreSQL background jobs, a separate worker with fenced leases/retries and reference-only job/vacancy audit records.
- Staff sign-in/sign-out, a protected assigned-vacancy workspace, and server-side
  candidate ownership/staff assignment checks.
- One-time administrator setup and a protected console for accounts, roles,
  vacancy records, assignments and applications; the provisioning CLI is removed.

Role-brief forms, Alibaba AI scorecard proposals, plain-language revisions, explicit proposal application, version history and approval by assigned staff (HR or hiring manager) are implemented. No manual scorecard entry is required or accepted by the vacancy APIs.
Resume submission, source-supported evidence extraction, original-file storage, mandatory-rule
confirmations and evidence-based weighted matching are implemented. Staff can run matching and inspect
partial/final rubric points, citations and history. Quality validation, ranking, hiring outcomes,
The two event-driven LangGraph workflows are implemented with explicit rollout opt-in; project uploads/RAG and required DISC/IQ result uploads and report interpretation are implemented. The sections below describe the intended product and architecture.

**Selected database: PostgreSQL.** The planned design stores application records
and original uploaded files in PostgreSQL, using `BYTEA` for binary content and
pgvector for project-document embeddings. Connection/session infrastructure, identity/access records and versioned manual vacancy configurations are implemented.
Deterministic eligibility and candidate answer schemas are implemented. Matching proposals and deterministic weighted calculations are implemented; project storage/RAG, DISC/IQ result storage and orchestration are implemented. Alibaba calls use the shared LangChain adapter with bounded HTTPX transport.



## Share via Cloudflare tunnel

The browser calls the API on the site's own origin (`NEXT_PUBLIC_API_URL=/api`), and
`frontend/next.config.ts` forwards `/api/*` to FastAPI. That way one public URL serves
both the site and the API, and the host-only session cookie keeps working. To let someone
try the local Docker stack:

1. Start a quick tunnel and keep the terminal open:
   `cloudflared tunnel --url http://localhost:3012`. It prints a
   `https://<random>.trycloudflare.com` URL.
2. In the root `.env`, add that exact URL to `CORS_ORIGINS` (keep `http://localhost:3012`),
   for example `CORS_ORIGINS='["http://localhost:3012","https://<random>.trycloudflare.com"]'`,
   and set `AUTH_COOKIE_SECURE=true`. Never wildcard `*.trycloudflare.com`: anyone's tunnel
   would then be a trusted origin.
3. Apply the settings:
   `docker compose up -d backend frontend`, then
   `docker compose exec frontend rm -rf .next/dev/cache && docker compose restart frontend`.
4. Test the URL in an incognito window (sign in, vacancies, admin), then share it. Give
   visitors their own accounts rather than an administrator login.
5. Press Ctrl+C in the cloudflared terminal to stop sharing. The URL changes on every
   restart, so repeat steps 2 and 3 for a new tunnel.

Sign-in and registration rate limits use the visitor's real address. The backend honours
`CF-Connecting-IP` (then the right-most `X-Forwarded-For` entry) only from peers listed in
`TRUSTED_PROXIES`. Compose sets this to `["frontend"]`; requests from any other peer use the
socket address. With `AUTH_COOKIE_SECURE=true`, Safari will not sign in over plain
`http://localhost`; Chrome and Firefox will.

## Resume submission and secure storage (delivery Step 8)

**Implemented:** candidates open **Resume Submission** from `/candidate`, or directly visit
`/candidate/resume`. This is a private input page, not a job board or application-tracking portal.
Candidate mandatory-rule answers are implemented alongside Resume Submission. Required DISC and IQ result uploads and descriptive interpretations are implemented. Staff questionnaire drafting/publication and deterministic eligibility are implemented.

### Submission setup and behaviour

1. HR/hiring managers create a vacancy and any assigned HR or hiring manager approves a complete scorecard.
2. The signed-in candidate explores `/candidate/vacancies`, opens an approved role and selects **Apply / Upload resume**.
3. The backend creates or reuses their application for that vacancy using session identity, then opens `/candidate/resume?application_id=...`. Candidates cannot supply another owner or restore an archived application. Only their own upload contexts are offered; HR linking is no longer required.
4. Choose one PDF/DOCX and submit. The page shows transfer progress, validation errors and an
   inline acknowledgement. Uploading also reads bounded plain text for a private preview; it does not enqueue AI evidence extraction, scoring or an LLM call.
5. A changed file creates a new version, retaining the original bytes and metadata of earlier
   versions. Each document pins the approved configuration in effect for that upload. Repeating
   the latest bytes under the same approved configuration creates no duplicate document; the
   original saved filename is retained even if a different filename was supplied.
6. Network retries use the same `Idempotency-Key` and identical file/name. The backend returns
   the original saved document. Reusing that key with different content or a different filename
   returns 409. Keys are scoped to the application and stored as plain retry identifiers. A new key for identical
   latest bytes creates only a receipt, not another binary/version.
7. Archived vacancies reject NEW uploads; owning candidates and assigned staff can still read
   retained files. A replay may confirm a previously accepted request after archive. Soft-deleting
   an application, candidate or vacancy revokes the corresponding access while retaining originals.

### Storage and API

| Table | Stored data |
| --- | --- |
| `documents` | Application, approved configuration, version, sanitised original basename, detected format/MIME type, size, uploader, validation/security/text status and timestamps. No file checksum is stored. |
| `document_contents` | Original `file_bytes` in PostgreSQL **BYTEA** plus readable `extracted_text` in **TEXT**, one-to-one with document metadata. Binary/text content is excluded from metadata lists and retrieved through separate authorised endpoints. |
| `resume_upload_receipts` | Plain `idempotency_key`, `submitted_filename`, application/document references and uploader. Retries compare that name, file type and original bytes directly; no payload or key hash is stored. |

Metadata, bytes, receipt and reference-only submission/version audit events commit atomically.
Concurrent requests lock the vacancy then application; version numbers and receipt keys have
unique constraints. Earlier version numbers are not reused. Binary content and receipts have
append-only PostgreSQL guards. Integer IDs and final timestamp columns follow project conventions.
No file deletion endpoint is introduced. The same file bytes are returned on authorised download.

| API | Access / result |
| --- | --- |
| `GET /candidate/resume-contexts` | Candidate-only own approved bindings, or existing file contexts, plus configured file limit. |
| `GET /applications/{application_id}/resumes` | Owning candidate's metadata/version list and upload availability. |
| `POST /applications/{application_id}/resumes` | Owning candidate; approved active vacancy required for new uploads. Multipart field **file**, `Idempotency-Key` (8–128 allowed characters), valid session, CSRF and trusted Origin. Returns 201 for a new version; 200 for a replay/duplicate. |
| `GET /applications/{application_id}/resumes/{document_id}/download` | Owning candidate only, attachment-only original bytes. |
| `GET /staff/applications/{application_id}/resumes` | HR/hiring manager with current vacancy assignment. Administrators have no implicit bypass. |
| `GET /staff/applications/{application_id}/resumes/{document_id}/download` | Same assigned-staff restriction. |

All lookups bind the document to the authorised application. Downloads use attachment headers,
safe encoded filenames, `no-store`, `nosniff` and a sandbox policy; there are no public storage URLs.
The input page exposes no internal scores, screening status, recruiter notes or other candidates.

### Readable resume text and hash-free storage

All resume-related hashes are removed: `documents.sha256`, receipt `payload_hash` and receipt
`idempotency_hash` are not in the pending schema. Authentication/session hashes and background-job
idempotency remain unchanged. The upload key remains a retry identifier, not an authentication
credential. Replays compare `submitted_filename`, file type and the original bytes exactly;
latest-file duplicate detection compares size, configuration and actual bytes without hashing.

After structural validation, a second bounded subprocess reads plain PDF text with pypdf or
DOCX paragraph/header/footer text with defusedxml. It performs no OCR or LLM calls, infers no
skills and assigns no scores. It does not replace the later source-supported Evidence Extraction
Agent. Reading order/formatting may differ from the original. Unsafe display controls are removed.

`document_contents.extracted_text` is readable PostgreSQL TEXT. It can be inspected in DBeaver
or with **View extracted text** beside each submitted resume. The original BYTEA is unchanged.
Document metadata records `text_status` (`extracted`, `partial_text`, `needs_ocr`, `no_text` or
`extraction_failed`), `text_truncated` and `extraction_version=resume-text-v1`.
The text cap is `RESUME_TEXT_MAX_CHARS` (200,000 characters by default); the original is retained
even if extraction times out, fails or is truncated. A PDF page without selectable text is only
flagged as potentially needing OCR; no missing text is invented.

| Text API | Access |
| --- | --- |
| `GET /applications/{application_id}/resumes/{document_id}/text` | Owning candidate; no-store JSON containing readable text and extraction status. |
| `GET /staff/applications/{application_id}/resumes/{document_id}/text` | Assigned HR/hiring manager only. |

The UI renders this as escaped text, never HTML. Extracted personal data is not copied into audit
or LLM logs. Text is generated for new versions at upload time; existing immutable originals are
not silently rewritten. A later evidence-processing step can provide reviewed reprocessing.
Migration `0008_resume_documents` was revised before being applied to the development database;
run it explicitly using the commands below. No existing development files were removed.

### Validation and actual security coverage

Default original size is **10 MiB** (maximum configurable 25 MiB). The server bounds the complete
multipart body to the configured file limit plus 64 KiB overhead, even for streamed requests,
then accepts exactly one file and no extra form fields. A bounded read independently enforces
the file limit. Browser MIME types are ignored: the server checks signatures and actual structure,
requires matching `.pdf`/`.docx` extension and rejects empty/malformed files. Filenames are reduced
to a control-character-free basename; they are never used as filesystem paths.

- PDF: strict structural parsing; reject encryption/password protection, excessive pages,
  excessive object/depth complexity and detected active actions/JavaScript/forms/attachments.
  Scanned/image PDFs can be stored. PDFs without readable text are marked `needs_ocr`; optional background vision OCR is available in Step 9.
- DOCX: valid OOXML package and main document; reject traversal paths, duplicate entries,
  encrypted/symlink/unsupported archive members, embedded executables/macros/OLE/ActiveX,
  unsafe external relationships and unsupported field instructions. Plain HTTP(S)/mailto
  hyperlinks are permitted but never fetched. XML DTDs/entities are rejected. Archive limits:
  200 entries, 20 MiB expanded by default, maximum 100:1 expansion per entry.
- Parsing runs in a separate subprocess with no application secrets passed in its environment,
  a 5-second CPU limit, wall timeout (10 seconds by default), disabled file writes via file-size
  limit and a 512 MiB address-space limit on Linux. Local macOS has CPU/wall bounds; memory
  bounding is Linux-specific. Use the Linux Docker runtime on Windows.

**No antivirus/malware-scanning service is installed.** Accepted files are labelled
`validated_unscanned`, not certified clean. Structural checks do not detect every malicious
document or viewer exploit; originals remain untrusted. Antivirus/CDR integration, deployment
quotas/rate limits and retention/backup operations require a later reviewed implementation.
Step 8 uploads do not trigger AI extraction. Step 9 adds staff-triggered extraction/OCR separately. There is no screening, DISC processing, JobStreet integration, public job browsing,
scheduling or invitations in this step.

### Setup, files and validation

Shared root `.env` / `.env.example` settings (forwarded to backend and worker):

```dotenv
RESUME_MAX_BYTES=10485760
RESUME_DOCX_MAX_UNCOMPRESSED_BYTES=20971520
RESUME_MAX_PAGES=200
RESUME_VALIDATION_TIMEOUT_SECONDS=10
RESUME_TEXT_MAX_CHARS=200000
```

```bash
docker compose build backend frontend
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d --force-recreate backend worker frontend
```

Migration `0008_resume_documents` creates the storage tables without rebuilding existing
identity/application data. Migrations remain explicit. Local backend: `uv sync --locked`;
new runtime libraries are `python-multipart`, `pypdf` (validation only) and `defusedxml`.
The candidate page reuses Next.js, React, Tailwind/motion styling and an XHR transfer-progress
callback. Postman **Resumes** includes candidate/staff list/download and multipart upload;
set explicit application IDs and choose a local fixture file. Writes are disabled unless
`allow_resume_uploads=true`.

| Area | Main files |
| --- | --- |
| Persistence | `models/document.py`, `crud/documents.py`, `0008_resume_documents.py`. |
| Contracts/services | `schemas/document.py`, `services/documents.py`, bounded `services/resume_validation.py` and `services/resume_text.py`. |
| HTTP | `api/routes/documents.py`, explicit `main.py` registration, existing authentication and CSRF dependencies. |
| Candidate UI | `components/resume-submission.tsx`, `/candidate/resume/page.tsx`, candidate-home entry link. |
| Tests | Real PDF/DOCX fixtures, API ownership/download/version tests and PostgreSQL concurrency tests. |

Run `uv run --locked pytest` from backend using a **new empty** `TEST_DATABASE_URL` for
migrations/schema/concurrency checks. Run frontend `npm run lint` / `npm run build` and browser
checks against an isolated account/database. Tests never need live LLM access or real resumes.


## LLM call logging and reported token usage

**Implemented:** one `llm_calls` row per locally identified provider request attempt. Token
usage belongs to that row; no separate usage-event table is created. The existing
`audit_events` table continues to record workflow actions. There is no cost calculation or
new dashboard, and no additional `.env` variables are required.

| Recorded fields | Meaning |
| --- | --- |
| Integer `id`; unique `(job_id, attempt, agent_name, call_number)` | Stable local request identity. A duplicate reservation does not issue another provider request. |
| `call_purpose`, `parent_call_id` | Initial generation, plain-language revision, or task-specific call. Worker retries start a new attempt; historical repair records are retained. |
| `configuration_id`, `source_revision`, `job_id` | References to authorised input and output records. The saved proposal is retrieved through the job's existing `job_results`, not copied into the log. |
| Provider, requested/returned model, provider request ID | Safe provenance; returned fields remain null if absent or malformed. |
| Status, validation status, safe error code, duration and timestamps | Distinguishes a received but invalid answer from a failed provider request or interrupted execution. |
| `input_tokens`, `output_tokens`, `total_tokens` | Actual Alibaba `prompt_tokens`, `completion_tokens`, `total_tokens`; absent/invalid values stay **NULL**, never estimated or silently zeroed. |

The adapter reads the provider's [documented response usage fields](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions).
Only bounded identifier strings and non-negative integer usage fields are retained. Raw prompts,
response text, reasoning content, headers, credentials, arbitrary provider fields and private
candidate data are excluded from `llm_calls`.

### Debugging payloads (`llm_run_logs`)

Migration `0041_llm_run_logs` adds one `llm_run_logs` row per `llm_calls` row (`llm_call_id`,
unique) holding the developer copy of that call, recorded for every call with no setting.
Migration `0042_llm_run_log_agent` rebuilds the table to add `agent_name` before the timestamps,
copying existing rows with their ids and filling the agent from `llm_calls`.

| Column | Content |
| --- | --- |
| `agent_name` | Which agent made the call, copied from `llm_calls` (e.g. `staff_assistant`, `matching`, `resume_ocr`). |
| `request_payload` | The exact request body: model, messages, tools, `tool_choice`, temperature, `max_tokens` and extra body options. The API key is sent as a header and never stored. Inline base64 images become `[inline image/png omitted, N characters]`; if a payload exceeds 2 MB, strings over 20,000 characters are cut. |
| `response_payload` | The provider's raw JSON response (null when none arrived, e.g. a timeout). |
| `http_status`, `error` | HTTP status and the provider failure detail (`timeout`, `invalid_tool_calls`, `missing_tool_call`, `tool_arguments_invalid`, …). |

The row is written best-effort in its own transaction after the request finishes, so a logging
failure never changes the call's outcome. **It contains prompts and candidate data** (resumes,
answers, staff chat): no API endpoint exposes it; read it with database access only, e.g.

```sql
SELECT c.job_id, c.call_number, c.validation_status, l.error, l.request_payload, l.response_payload
FROM llm_calls c JOIN llm_run_logs l ON l.llm_call_id = c.id WHERE c.job_id = 320 ORDER BY c.call_number;
```

There is no automatic expiry yet; purge old rows on a schedule appropriate for your environment.
Failed staff-assistant rounds now also record the specific provider reason in
`llm_calls.error_detail` (shown as `failure_reason` in job call summaries).

### Lifecycle and durability

```text
start accounting row → commit/close → provider request
    → record safe response metadata/usage → commit/close
    → validate → completed (passed or failed)
               or provider failure / interrupted execution
```

Accounting uses short independent transactions, not the proposal-completion transaction. No
accounting transaction is held open during a network call. A recorded response and its usage
survive failed validation, a lost lease or rollback of proposal completion. A valid lease is
required to reserve a NEW request; a lease is deliberately not required to record the outcome
of an already-started request. This never authorises saving stale job results.

If a worker disappears, normal job lease recovery marks open calls `interrupted`. Any known
usage remains intact. An interrupted row may accept a late response and final outcome; completed
or failed rows, recorded response metadata and source identity are protected against rewriting.
ORM checks plus PostgreSQL triggers prohibit physical/soft deletion of these accounting rows.
Creation/update/deletion timestamps remain the final columns, with `deleted_at` retained but
not exposed as an archival operation. No deletion endpoint is added.

Logging failure before the request prevents the provider call. A logging failure after a response
fails the job safely without deliberately repeating an expensive request. Database outages, a
crash before response recording, timeouts and incomplete/oversized responses can leave consumption
unknown. A started row records request intent; it does not prove the provider received or billed
the request. Crashes can still lead to another actual request on a later job attempt.
**These records do not guarantee complete or exactly-once billing accuracy.** Historical jobs are
not backfilled with invented consumption.

### Scoped API and aggregation

Existing `GET /staff/jobs/{job_id}` and scorecard proposal-list responses include:

```json
{
  "llm_calls": [],
  "llm_usage": {
    "call_count": 0,
    "reported_totals": {
      "input_tokens": null,
      "output_tokens": null,
      "total_tokens": null
    },
    "unknown_usage_calls": 0,
    "unknown_by_field": {},
    "in_progress_calls": 0,
    "interrupted_calls": 0,
    "inconsistent_usage_calls": 0,
    "coverage": "no_calls_recorded",
    "billing_complete": false
  }
}
```

Each total sums only known provider values across provider calls and worker retries (including historical repairs),
including invalid answers and failed jobs. If no value is reported for a field, its total is
null. A reported zero is preserved. `unknown_usage_calls` counts rows missing any main token
field; `unknown_by_field` reports missing counts separately for the three token fields.
Coverage is `no_calls_recorded`, `partial` or `reported` (all three main values present).
Reported totals are never recomputed: inconsistent provider totals are preserved
and flagged. `usage_consistent` is null when main values are incomplete and no inconsistency
can be established. Only the three main provider counters are stored; optional token breakdowns are ignored.

Only assigned staff can read this information through existing permission checks. Candidates
cannot inspect staff job logs. Timestamps use the existing Asia/Kuala_Lumpur display format.

### Setup and validation

```bash
docker compose up --build -d postgres backend
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d --force-recreate backend worker
```

Migration `0007_llm_calls` is forward-only and preserves existing data. Run it explicitly;
application startup does not migrate automatically. For local dependencies, use
`cd backend && uv sync --locked`. Run `uv run --locked pytest` with a **separate new empty**
`TEST_DATABASE_URL` for migration and PostgreSQL checks; no existing database is reset.
New tests use HTTPX MockTransport and synthetic responses, not paid/live Alibaba requests.

| Files | Responsibility |
| --- | --- |
| `models/llm.py`, `0007_llm_calls.py` | Table, constraints, retention and immutability guards. |
| `crud/llm_calls.py`, `services/llm_calls.py` | Stable reservation, independent persistence, interrupted-call recovery and summaries. |
| `agents/scorecard_drafting.py`, `workers/process_jobs.py` | Per-request observation and worker-owned job context. |
| `services/jobs.py`, `services/audit.py` | Scoped summaries, recovery integration and safe failure codes. |
| `tests/test_llm_calls*.py`, existing scorecard tests | Mocked usage, single-attempt validation, retries, failures, stale leases, rollback, isolation and retention checks. |


## AI scorecard generation (delivery Step 7)

**Implemented scope:** a single Scorecard Drafting Agent with Alibaba Cloud Model Studio,
not a multi-agent/LangGraph workflow. The existing PostgreSQL worker executes two code-owned
tasks: `scorecard.generate` and `scorecard.revise`. No Celery, RAG, JD generation, salary research,
resume screening, DISC processing, scheduling or invitations are added.

### Configuration and startup

Use the shared **root** `.env`. Copy these names from `.env.example` and configure a private
Model Studio API key, model and matching region/endpoint. Never prefix credentials with
`NEXT_PUBLIC_`, place them in Postman, or commit `.env`.

```dotenv
LLM_API_KEY=
LLM_BASE_URL=https://dashscope-intl.aliyuncs.com/compatible-mode/v1
LLM_MODEL=deepseek-v4.1-flash
LLM_EXTRA_BODY=
SCORECARD_TIMEOUT_SECONDS=45
```

The provider is any OpenAI-compatible chat-completions API (Alibaba Model Studio, OpenAI, a
self-hosted vLLM/SGLang server, ...): change `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL`, then
recreate `backend` and `worker`. `LLM_BASE_URL` must be HTTPS without credentials, query or
fragment; `/chat/completions` is appended. `LLM_EXTRA_BODY` is an optional JSON object of
provider-specific request options (blank = Alibaba `{"enable_thinking": false}`; vLLM/SGLang Qwen
uses `{"chat_template_kwargs":{"enable_thinking":false}}`; OpenAI uses `{}`). It cannot override
model, messages, token, temperature, tool or response-format fields. Legacy `DASHSCOPE_API_KEY` /
`DASHSCOPE_BASE_URL` are still read when the `LLM_*` names are unset.

The selected model is `deepseek-v4.1-flash` in **Singapore**. The adapter explicitly disables
thinking for scorecard drafting and validates JSON output server-side. Live account access remains
unverified. See [Alibaba DeepSeek API](https://docs.modelstudio.console.alibabacloud.com/en/model-studio/deepseek-api).
Keys are region-specific; Alibaba also supports workspace-specific
HTTPS `*.maas.aliyuncs.com/compatible-mode/v1` endpoints. Redirects are never followed. See [Alibaba endpoint configuration](https://www.alibabacloud.com/help/en/model-studio/base-url)
and [structured output](https://www.alibabacloud.com/help/en/model-studio/qwen-structured-output).
The adapter uses JSON Object mode plus independent Pydantic/domain validation; provider JSON mode
alone does not guarantee scorecard correctness. Credentials are forwarded only to backend/worker,
never the frontend. Missing credentials yield a safe 503; no live calls are made by automated tests.

```bash
docker compose up --build -d postgres backend
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d --wait worker frontend
```

After changing `.env`, recreate backend/worker services to load their new configuration.
No automatic migration or approval runs on startup. Local backend dependencies: `cd backend && uv sync --locked`.
The per-request timeout is bounded; `JOB_MAX_RUNTIME_SECONDS` bounds a whole job attempt.
Each generation stage makes one model request, without automatic output repair. Transient
network/429/5xx failures retry with existing worker backoff. Authentication/configuration failures and
invalid output fail without repeated job attempts. Slow calls may outlive shutdown grace until timeout;
lease fencing prevents them saving stale results. External provider calls may repeat after a crash and
may incur repeated charges; the database guarantees one saved result per job, not exactly-once API calls.

### API and data flow

All endpoints require an active, assigned HR/hiring-manager session. Mutations also require CSRF
and an allowed Origin. Use positive integer IDs; `version_id` is the configuration record ID.

| API | Purpose |
| --- | --- |
| `POST /staff/vacancies/{vacancy_id}/versions/{version_id}/scorecard-jobs` | Enqueue initial generation with `{ "revision": 1 }` and an `Idempotency-Key` header (8–128 allowed characters). Add `parent_job_id` and `instruction` for a plain-language revision. Reuse the same key/body after an uncertain network response; a different body needs a new key. |
| `GET /staff/vacancies/{vacancy_id}/versions/{version_id}/scorecard-jobs` | Latest 20 scoped jobs, statuses, safe failure reasons, immutable proposals and current staleness/application status. No raw prompts, credentials or lease tokens. |
| `GET /staff/jobs/{job_id}` | Existing scoped generic job progress/result/audit API. |
| `POST /staff/vacancies/{vacancy_id}/versions/{version_id}/scorecard-jobs/{job_id}/apply` | Apply a valid current proposal with `{ "revision": 1, "review_confirmed": true }`. Creates one immutable receipt and increments the draft revision. |
| `POST /staff/vacancies/{vacancy_id}/versions/{version_id}/approve` | Approval by any assigned HR or hiring manager with the current revision. AI cannot call this operation. |

1. Enqueue locks the vacancy, rechecks assignment/draft revision, and snapshots the saved brief,
   source configuration/revision, provider/model, endpoint and revision request.
   No candidate records are sent to the model. Job snapshots are immutable in ORM and PostgreSQL.
2. The worker claims a leased job, commits/closes the transaction, then performs the provider call.
   Junior/senior context is explicit in the prompt; inferred expectations are flagged for human review.
   Semantic job relevance still requires HR judgement; structural validation cannot certify it.
3. Under a current lease, completion locks the vacancy before the job, rechecks scope/source and
   saves the validated proposal in `job_results`, job success and reference-only audit events in
   one transaction. A changed source is recorded as stale; it is never automatically applied.
4. The review screen exposes assumptions and unsupported suggestions. Unsupported requirements
   are review notes, not mandatory rules. Missing candidate evidence remains **unknown**, not zero/failure.
5. Explicit application rechecks current staff access and source revision under the vacancy lock.
   `scorecard_applications` stores an append-only unique job/configuration/revision/actor receipt.
   Retries cannot create duplicate receipts or versions. Applying two proposals for the same source
   revision makes the other stale. Changed briefs, discarded drafts and approved versions block application.
6. An assigned HR or hiring manager approves the applied draft separately. Existing immutable approved configurations and
   prior generated proposals remain retained. DISC never affects screening weights or totals.

### Step 7 files and checks

LLM system instructions live in `backend/app/prompts/scorecard_drafting.py`.
The agent imports these definitions and supplies role context/schema separately. Prompt text
and the existing `scorecard-v1` provenance are unchanged by this extraction.

| Area | Files |
| --- | --- |
| Model contracts and provider | `schemas/scorecard.py`, `agents/scorecard_drafting.py`, `prompts/scorecard_drafting.py`; runtime `httpx` in `pyproject.toml`/`uv.lock`. |
| Persistence and lifecycle | `models/scorecard.py`, `crud/scorecards.py`, `services/scorecards.py`, `0006_ai_scorecards.py`; existing job, vacancy and audit modules extended. |
| HTTP and worker | `api/routes/scorecards.py`, explicit `main.py` registration, worker allowlist and safe provider failure codes. |
| UI | `components/scorecard-generator.tsx`, vacancy workspace/types and CSRF request helper. |

Run `uv run --locked pytest` from `backend/` with **a new empty** `TEST_DATABASE_URL` for
PostgreSQL concurrency/migration checks. Without it, PostgreSQL checks are explicitly skipped.
Automated provider checks use synthetic responses and HTTPX MockTransport, not live Alibaba calls.
Run `npm run lint` and `npm run build` from `frontend/`. The **AI Scorecards** Postman folder
requires `allow_ai_scorecard_changes=true` before sending writes; review targets and potential
provider charges first. Existing demo handlers remain development-only and independently gated.

## Role brief and AI scorecard foundation (delivery Step 4, revised)

**Implemented:** open **Staff workspace → Vacancies** (`/staff/vacancies`).
This is an internal workspace; it neither publishes jobs nor runs screening.

1. HR or a hiring manager creates a vacancy. The backend assigns the creator atomically.
   An administrator assigns additional staff and the HR reviewer through **Staff assignments**.
2. Enter the role title, JD, responsibilities, seniority, location and employment type.
   **Save role brief** works without any scorecard, but every required field (title, JD,
   responsibilities, seniority, location, employment type) must be filled before it can be saved;
   the backend rejects an incomplete brief with 422. Administrator title renames are the only exception.
3. Open **Scorecard → Generate scorecard** after saving seniority and a description or
   responsibilities. The PostgreSQL worker calls Alibaba Model Studio and returns a structured
   proposal: mandatory rules, weighted criteria, five anchors (0–4), assumptions and unsupported
   requirements. Initial generation works without project RAG. JD generation remains planned.
4. Review the read-only proposal and its notes. Request changes in plain language, or acknowledge
   the review and choose **Apply proposal to draft**. Applying records a receipt and updates the
   draft; it does not approve it. Only assigned staff (HR or hiring manager) can subsequently approve the saved version.
5. The backend rejects invalid output (duplicate names, missing descriptions/anchors, negative or
   over-precision weights, or totals other than exactly 100). Invalid responses fail immediately without automatic repair;
   transient provider errors use bounded worker retries. Source snapshots, safe model provenance,
   job results and application receipts are retained. Existing legacy scorecards remain reviewable.
6. Saving changed role details retires this draft's old rules/criteria/anchors through
   soft deletion, returning it to **Awaiting AI generation**. A no-op save preserves existing
   scorecard contents. Earlier approved versions are never modified. This prevents approval
   of a scorecard based on outdated role context.
7. **Assigned staff only** (HR or hiring manager) may approve a complete brief and valid saved scorecard. Exactly 100%
   non-negative weights and anchors 0–4 remain required. A role-only draft cannot be approved
   as screening-ready. Hiring managers and unassigned administrators cannot bypass approval.
8. Approved snapshots remain immutable, including PostgreSQL trigger protection. Create a
   new draft for changes. Current revisions and vacancy-row locks prevent stale/concurrent
   edits. Draft discard retains rows, and version numbers are never reused. Discarding the only
   draft of a vacancy that was never approved archives the vacancy as well (administrator soft
   deletion) and the response carries `"discarded": true`; vacancies with approved history keep it.
9. Studio **Archive** makes a vacancy read-only while retaining assignment-based history
   access. Administrator **soft deletion** additionally revokes assignment/application access;
   configuration history remains stored. Neither action physically deletes records.

Existing vacancy IDs, titles, assignments and application links are retained. Step 7 adds forward
migration `0006_ai_scorecards` and server-only Alibaba settings; run the explicit migration command below. Candidate interactions remain limited to
Resume Submission, DISC Result Upload and Clarification Response.

**Scoring contract (future screening):** points = `weight × evidenced rating / 4`, using
`Decimal`, rounding half-up to 2 decimals per criterion and summing those rounded points.
Mandatory rules are separate. Missing evidence remains unknown and goes to manual human
review; never silently assign zero or renormalise weights. DISC never contributes to scoring.

### Step 4 backend structure and data

| Module | Responsibility |
| --- | --- |
| `models/identity.py` | Stable existing vacancy IDs/access relationships; lifecycle relationship. |
| `models/vacancy.py` | `vacancy_lifecycles` (1:1 status extension), `vacancy_configurations` (1:many versions), `eligibility_rules`, `screening_criteria`, `rating_anchors`. |
| `schemas/vacancy.py` | Role-brief-only public inputs; separate internal scorecard schemas for generation. |
| `crud/vacancies.py` | Domain SQL reads/writes, scoped lookup and row locking; no HTTP handling or commits. |
| `services/vacancies.py` | Independent brief saves, stale-scorecard retirement, approval/lifecycle rules and transaction completion. |
| `api/routes/vacancies.py` | HTTP contracts, staff/HR/CSRF dependencies and error mapping; explicitly registered in `main.py`. |
| `alembic/versions/0004_vacancy_scorecards.py` | Forward backfill and immutability triggers; does not rebuild or reset existing tables. |

New domain APIs should follow `routes → services → crud → models`, with contracts under
`schemas/`; one CRUD module per domain, not per endpoint. Existing non-vacancy identity/admin
code remains in its established modules; a broader refactor is outside Step 4.
New tables use integer identity IDs and place approval timestamps before `created_at`,
`updated_at`, `deleted_at`. A related lifecycle table preserves the original vacancy table's
timestamp order. Approver references remain valid when accounts are soft-deleted.

### Scoped vacancy APIs

All endpoints below require a current staff session and vacancy assignment (except creation,
which assigns its caller). Every write also requires trusted Origin and CSRF. List/detail
return only authorised records; cross-vacancy version IDs return 404. Administrator status
does not bypass scope. No candidate-facing vacancy endpoints were added.

| API | Purpose |
| --- | --- |
| `GET /staff/vacancies` | Search/paginate assigned vacancies; optional `status=draft/approved/archived`. |
| `POST /staff/vacancies` | Create from role details only; first draft and creator assignment are atomic. |
| `GET /staff/vacancies/{id}` | Detail, preview/readiness and retained active configuration versions. |
| `POST /staff/vacancies/{id}/drafts` | Clone a chosen same-vacancy `source_version_id`, or latest retained configuration; blank setup if none. |
| `PUT /staff/vacancies/{id}/versions/{version_id}` | Save role details using current `revision`, independently of scorecards. Changed context retires draft scorecard contents. |
| `POST /staff/vacancies/{id}/versions/{version_id}/approve` | Assigned HR or hiring manager validates and approves using current `revision`. |
| `DELETE /staff/vacancies/{id}/versions/{version_id}` | Discard a draft using a JSON body containing current `revision`. Returns the vacancy with `discarded: true` when the vacancy itself was archived because it had no other version. |
| `POST /staff/vacancies/{id}/archive` | Operational archive, preserving scoped read access to history. |

### Setup and verification

Use the existing shared root `.env`; no new environment variables or packages are required.
Start PostgreSQL with `docker compose up -d --wait postgres`, then from `backend/`:

```bash
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked uvicorn app.main:app --reload --port 8012 --no-proxy-headers
```

From `frontend/`, run `npm run dev` (port 3012). Staff can approve only vacancies
assigned to them; an administrator manages assignments. Existing unassigned legacy vacancies
also need an explicit assignment. Forward migrations retain existing data; this migration
intentionally refuses destructive downgrade. Production migration/deployment is not performed.

For checks, configure **a new, empty, separate PostgreSQL test database**, then run:

```bash
cd backend
TEST_DATABASE_URL='postgresql+psycopg://USER:PASSWORD@localhost:PORT/EMPTY_TEST_DB' uv run --locked pytest
cd ../frontend
npm run lint
npm run build
```

Without `TEST_DATABASE_URL`, PostgreSQL migration/concurrency/trigger checks are skipped.
The PostgreSQL test fixture refuses a non-empty database. See `postman/README.md` for the
**Vacancies** folder, which includes the manual setup APIs and skips writes by default.

**Implemented:** candidate resume submission and versioned original-file storage.
**Implemented:** mandatory-rule answers and deterministic eligibility. **Still planned:** DISC forms and interpretation, quality validation and later screening,
JD generation, project RAG, salary research and separate DISC interpretation. Candidate
interaction remains limited to Resume Submission, DISC Result Upload and Clarification Response.
Authenticated candidate vacancy browsing and self-application are implemented. JobStreet integration, application-status tracking, scheduling and invitations remain excluded.

## Technology stack and implementation status

| Layer | Technology | Purpose in WeHire | Status |
| --- | --- | --- | --- |
| Frontend | Next.js App Router, React, TypeScript | Three candidate input forms, HR dashboard and hiring-manager workspace. | Candidate sign-up/account confirmation, staff sign-in/out, protected admin/staff workspaces and setup implemented; role-brief workspace and read-only scorecard review implemented; AI scorecard proposal generation/revision/application implemented; resume submission/upload/download implemented; mandatory-rule answers and staff eligibility review implemented; required DISC/IQ upload forms, report interpretation and application review implemented. |
| Styling | Tailwind CSS | Separate candidate and HR themes and responsive components. | Installed; redesigned identity/admin pages and manual vacancy workspace implemented. |
| API | Python 3.12+, FastAPI, Uvicorn | Authenticated endpoints, uploads, workflow requests and result retrieval. | Health, authentication, admin/access, scoped vacancy/version/approval and AI scorecard generation/revision/application endpoints implemented. |
| Configuration | pydantic-settings | Backend environment configuration and validation. | Implemented for shared root configuration, database and authentication settings. |
| Request and result validation | Pydantic | Typed API schemas and structured agent results. | Role-brief inputs and structured AI scorecard/result contracts implemented; candidate-processing schemas planned. |
| Main database | PostgreSQL | Relational records, versions, permissions, processing jobs and audit events. | Identity/access, vacancy versions, background jobs/results, worker presence, audit and screening-result tables implemented. |
| Original file storage | PostgreSQL `BYTEA` | Store actual PDF, DOCX, PNG and JPG bytes in a separate content table. | Implemented for original PDF/DOCX resumes; project and DISC/IQ image storage are implemented. |
| Flexible structured fields | PostgreSQL `JSONB` | Versioned extraction details, warnings and agent result payloads. | Implemented for job snapshots and scorecard proposals; source-supported candidate evidence is implemented; IDs, relationships and core scores remain typed columns/tables. |
| Database access | SQLAlchemy with Psycopg 3 | Database models, transactions, connection pooling and PostgreSQL access. | Implemented; sessions require explicit commit. |
| Schema migrations | Alembic | Reproducible changes to tables, constraints, indexes and extensions. | Baseline, identity/admin, vacancy/scorecard and background-job/audit migrations implemented. |
| Project RAG | pgvector extension and Python integration | Similarity search over permission-scoped project passages. | Proposed; extension and Python dependency not installed. |
| Agent orchestration | LangGraph | Stateful nodes, conditional routing, parallel checks and human review pauses. | Proposed; not installed. |
| Model and tool integrations | Provider SDKs; optional LangChain integrations | Structured model calls, embeddings and approved external research tools. | Alibaba Model Studio scorecard adapter implemented using HTTPX; model/region/key are server-configurable. Local Qwen embedding/reranking selected; Tavily Basic Search is the selected salary research tool. |
| Text document parsing | `pypdf`, defusedxml, pypdfium2 and Pillow | Extract readable text and source locations from PDF and DOCX uploads. | pypdf installed for bounded structural validation. Shared source-mapped PDF/DOCX parser, structured evidence extraction and bounded same-model vision OCR implemented; see Step 9 limitations. |
| Image and scanned-document processing | Pillow plus an OCR engine or vision-capable model | Validate images and read scanned resumes or DISC screenshots. | Proposed; OCR/vision provider to select and evaluate. |
| Authentication | WeHire-managed accounts, hashlib SHA-256, opaque cookie sessions | Password verification, session expiry/revocation and record permissions. | Implemented, including administrator-managed passwords; self-service recovery and MFA planned. |
| Background processing | Python worker with PostgreSQL jobs, leases and audit records | Safe background execution, retries and recovery; no broker or LLM auditor. | Infrastructure, development demo and Alibaba scorecard generation/revision handlers implemented. Resume extraction and matching handlers implemented; quality validation remains planned. |
| Testing | pytest, HTTPX, FastAPI TestClient | API checks and future ownership, scoring and workflow tests. | Health, authentication, permissions, administration, setup, scorecard foundations, job concurrency/recovery, audit immutability and PostgreSQL checks implemented; recruitment-processing tests planned. |
| Frontend checks | ESLint, TypeScript and Next.js build | Linting, type validation and production build checks. | Configured in scaffold. |
| Local development environment | Docker Compose, PostgreSQL 17, Python 3.12/uv and Node 24 images | Frontend/backend/database/worker with isolated dependencies, health checks and application source reload. | Implemented; host-based frontend/backend development remains supported. |
| Backend dependency management | uv, pyproject.toml and uv.lock | Runtime/dev dependency declarations, locked resolution and local environments. | Migrated from pip requirements; dev tools are grouped separately. |

These choices describe the target architecture. Do not assume adding a library
automatically provides authorisation, reliable retries or a complete RAG system.
Pin compatible dependency versions when the corresponding module is implemented.

## Where each uploaded file and result is stored

The original file, extracted information and AI output are different records.
Store raw bytes in PostgreSQL; do not convert files to Base64 strings for storage.
The vector index contains project passage embeddings, not the original files.

| File or information | PostgreSQL representation | Processing technology | Access and usage |
| --- | --- | --- | --- |
| Resume PDF or DOCX | `documents` metadata linked to an application; `document_contents.file_bytes BYTEA`. | PDF/DOCX parser; OCR/vision for scanned pages; Evidence Extraction Agent. | Owning candidate and authorised staff; extracted job evidence supports screening. |
| Project PDF or DOCX | Staff-owned `library_documents`, immutable versions and separate `library_contents` BYTEA. | Safe parser, token chunks and pgvector foundation; models/adapters await selection. Scans are flagged for OCR. | Uploader-only access initially; future vacancy drafting can consume selected authorised passages. |
| DISC screenshot PNG or JPG | Application-linked `documents` record and `BYTEA` content. | Image validation, OCR/vision, field review and DISC Interpretation Agent. | Owning candidate and authorised staff; separate from screening and company RAG. |
| Resume evidence | `evidence_extractions`, `evidence_sources` and `candidate_evidence` records with document/version and actual page/structural references. | Evidence Extraction Agent and schema validation. | Scoped screening and HR review. |
| Screening criteria and scores | Versioned `scorecards`, `scorecard_criteria`, `screening_results` and per-criterion ratings. | Matching Agent proposes ratings; backend calculates totals. | HR views scores and outcomes; candidate forms show submission acknowledgements only. |
| DISC fields and explanation | Separate `disc_reports` records with document reference, reported fields, source regions, uncertainty and AI version. | DISC Interpretation Agent; preserve human corrections separately. | Never included in screening scores, ranking, queues or salary calculations. |
| Project RAG passages | `library_chunks`, `library_indexes` and separate `library_embeddings`, with document/version/source references. | Local Qwen adapters and permission-filtered exact cosine search; reindex after configuration. | Backend checks uploader ownership and selected active document versions before model calls/search. |
| Salary evidence and proposal | `salary_research` records with ranges, source URLs/dates, basis, assumptions and approval state. | Approved research tools, Salary Research Agent and deterministic calculations. | HR/manager access; private source files never sent to public search. |
| Workflow and audit history | `processing_jobs`, `job_results`, `worker_presences`, `audit_events` and `llm_calls`; `recruitment_runs` and private `recruitment_checkpoints` are implemented. | LangGraph, backend worker and audit service. | Restricted staff access; avoid copying file bytes or full private documents into logs. |

Use foreign keys to link these records, including company/project scope where
applicable. A `document_contents` row belongs to one document version. Keep file
bytes separate from metadata so list and dashboard queries do not load the entire
file. Avoid `SELECT *` or automatic ORM loading of binary content in ordinary views.

File upload and processing flow:

```text
Next.js upload form
  -> FastAPI verifies identity, ownership, file type and configured size limit
  -> PostgreSQL saves document metadata and BYTEA content in one transaction
  -> Worker reads the authorised document ID and runs extraction
  -> Screening evidence, project RAG passages or a separate DISC record is saved
  -> HR dashboard retrieves authorised results; input forms show submission acknowledgements
```

The file-download endpoint checks permissions again before returning bytes with
the correct content type. Agents receive bounded, authorised content through
backend tools, never database credentials or unrestricted database access.

Set upload and per-company storage limits, and include binary content in backup,
restore and retention planning. PostgreSQL file storage increases database size;
benchmark realistic uploads and processing workloads before production rollout.
Object storage is not required for the selected initial design.

## Candidate input scope

WeHire provides authenticated vacancy browsing and self-application, followed by these scoped input pages (resume submission, mandatory-rule answers and required DISC/IQ result uploads are implemented):

1. **Candidate Portal Resume Submission:** upload a PDF/DOCX resume for a specific
   HR-configured vacancy and start the screening process.
2. **WeHire Candidate DISC Result Upload:** attach a required completed external
   DISC screenshot to the same application for separate HR interpretation.
3. **IQ Test Result Upload:** upload the required completed IQ challenge/test screenshots.
4. **Candidate Portal Clarification Response:** answer published mandatory-rule
   questions using Yes / No / Need to discuss. This is not a post-screening follow-up conversation.
   Published mandatory questions and answer history are available within Resume Submission; HR reviews deterministic eligibility separately.

The resume is assumed to be uploaded through this input interface. External job
platforms and their integrations are outside this task. WeHire does not provide a
public job board, application-tracking dashboard, candidate
chatbot, profile-management area or candidate screening-result page.

Candidates browse approved vacancies while signed in and self-apply to the selected vacancy. An approved version with mandatory rules is listed, viewable and open for applications only once its mandatory questionnaire is published; approving a new version with rules hides the vacancy again until that version's questions are published. Versions without mandatory rules, and external vacancies (never listed), are unaffected. The backend creates/reuses their owned application; arbitrary application IDs never confer access.
Backend authentication or application-bound secure access must still verify the
candidate and ownership for uploads and replies. A hidden form field alone is
not authorisation. Show submission acknowledgements and validation errors inline;
screening scores, outcomes and DISC explanations are reviewed in the HR workspace.

HR keeps manual/AI vacancy drafting, project RAG, salary research, approved
scorecards, screening queues, human outcomes, the separate DISC tab and the HR
assistant. Approving/activating a vacancy means enabling its internal screening
configuration, not publishing a public WeHire job listing.

## Planned recruitment workflow

```mermaid
flowchart TD
    A[Hiring manager defines project, role and seniority] --> B{Choose vacancy setup}
    B -->|Manual role brief| B0[Enter role details and save independently]
    B0 --> B2[AI proposes scorecard for HR review]
    B -->|AI assisted| A1[Retrieve authorised project context and research market salary]
    A1 --> B1[Generate editable level specific vacancy draft]
    B2 --> C[Assigned HR or hiring manager reviews and approves the completed configuration]
    B1 --> C
    C --> D[Activate internal vacancy and screening configuration]
    D --> D1[Candidate browses approved vacancies and self-applies]
    D1 --> E[Candidate submits resume through their owned application]
    E --> F[Validate files and extract source-linked evidence]
    C --> C1[Clarification Agent drafts mandatory-rule questions]
    C1 --> C2[Assigned HR or hiring manager approves publication]
    D1 --> C3[Candidate answers published questions]
    C2 --> C3
    C3 --> G[Deterministically map answers to mandatory-rule eligibility]
    F --> H[Assess match against the approved scorecard]
    G --> I[Validate evidence and screening results]
    H --> I
    I --> J[Orchestrator applies approved routing rules]
    J --> K[Manual review]
    J --> M[Requirement confirmation]
    J --> N[Priority or standard review]
    K --> P[Recruiter reviews evidence and decides]
    M --> P
    N --> P
    P --> Q[Save reviewed screening result and shortlist status]
    P --> R[Hold or reject with recorded reason]
    E -. Separate required upload .-> W[Candidate uploads completed DISC result screenshot]
    W --> X[Validate file and extract reported results]
    X --> Y[DISC Interpretation Agent prepares source-linked explanation]
    Y --> Z[HR views DISC record separately from screening scores]
```

Eligibility uses candidate-reported mandatory-rule answers; matching uses extracted resume evidence.
The Clarification Agent only drafts mandatory-rule questions before candidate answers. There is no
automated post-screening question/reply/rerun loop. Unclear resume details remain for manual review.
Queues organise recruiter work; they are not final hiring decisions. Reliability
issues take precedence over ranking, and unresolved cases return to HR.
The separate DISC branch attaches a separate record to the application; it does
not feed eligibility, match scoring, ranking, queue priority or automated decisions.

This workflow ends with the reviewed candidate screening result and the separate
uploaded DISC result and AI explanation. HR records shortlist, hold or rejection
status with a reason; shortlisting does not start another automated stage.
Interview scheduling, time-slot selection, calendar or Gmail invitations, interview
question generation and scoring, final hiring, offers, background checks and
onboarding are outside this scope.

## Step by step implementation plan

Follow these steps as the development checklist for the designed system. They
describe the target delivery sequence. The scaffold and PostgreSQL connection,
session and migration foundation, identity/access, and manual vacancy/scorecard setup are implemented.
The numbered sections here describe the broader product workflow; delivery Step 4
(manual setup) is documented below. Background jobs and job/vacancy audit records are implemented. Scorecard drafting and resume upload/storage are implemented; source-supported evidence extraction is implemented; project and DISC/IQ uploads and orchestration are implemented; Quality Validation remains planned. Each step identifies its
tech stack, work, responsible component, saved output and completion check.
Technologies named in these steps are planned unless the stack table above marks
them as installed. No additional dependencies are installed by this document.

Build the prerequisites first. Eligibility (Step 10 part 2) uses published-question
answers; matching (Step 11) uses extracted resume evidence. These have separate inputs. The independent
DISC branch (step 16) can run independently once an application exists; it never
blocks or feeds screening. Add audit events and access checks as each module is
built, and verify them throughout rather than waiting until the final step.

### Step 1 Establish identity and access controls

- **Tech stack:** Next.js/React/TypeScript sign-in UI; FastAPI authentication dependencies; verified
  WeHire-managed email/password accounts and opaque cookie sessions; SQLAlchemy and PostgreSQL for memberships and
  access scope. Backend code enforces ownership and permissions.
- **Build:** HR and hiring-manager sign-in plus authenticated or application-bound
  candidate input access; company, project and assigned-vacancy permissions;
  backend ownership checks for every upload and clarification request.
- **Responsible:** authentication and authorisation services, enforced in backend code.
- **Output:** authenticated actor context and permission-scoped API access.
- **Complete when:** one candidate cannot read another candidate's application,
  uploads or clarification requests, and staff cannot access unassigned records.

### Step 2 Create records storage and workflow foundations

- **Tech stack:** PostgreSQL relational tables, BYTEA for original files and JSONB for flexible agent data;
  SQLAlchemy and Psycopg 3 for transactions; Alembic for migrations; Python job processing and
  persistent workflow/audit records. Database credentials stay in backend environment
  configuration.
- **Build:** records for projects, document versions, vacancies, scorecards,
  applications, evidence, agent runs, reviews and separate DISC reports in PostgreSQL.
  Add document metadata and separate BYTEA content tables, processing states,
  bounded retries and audit events.
- **Responsible:** backend services and the Orchestrator workflow.
- **Output:** persistent case state with task IDs, input/output references and versions.
- **Complete when:** failed work can resume safely, repeated requests do not create
  duplicate results, and each action has a restricted audit trail.

### Step 3 Upload project files and prepare RAG (implemented as Step 16 below)

The current implementation uses a simple private staff document library (API only; files are uploaded
and selected from the vacancy Role brief tab), without project creation
or grouping. See Step 16 for the canonical scope, permissions, pgvector setup and local model
configuration. Readable files can be parsed/chunked now; live embedding/retrieval is blocked until
an embedding model, dimensions and adapter are chosen. Selecting/uploading project documents for a
vacancy draft is implemented (see *Vacancy project context*); the Vacancy Drafting Agent is not.

### Step 4 Capture the hiring brief and choose the creation path

- **Tech stack:** Next.js App Router, React, TypeScript and Tailwind forms; FastAPI/Pydantic input validation;
  SQLAlchemy/PostgreSQL for the hiring brief and vacancy draft. Manual entry does not require an
  LLM call.
- **Build:** a form for role, project, junior/mid/senior level, responsibilities,
  relevant experience, location, working arrangement, employment type and headcount.
- **Responsible:** hiring manager and HR through the vacancy workspace.
- **Output:** a saved brief and a manual or AI-assisted creation choice.
- **Complete when:** manual entry works without project files or AI research, and
  the AI path receives explicit role scope and seniority rather than guessing them.

### Step 5 Research and review the proposed salary

- **Tech stack:** Salary Research Agent using the selected LLM SDK and approved web-search/research tools;
  Python numerical calculations; PostgreSQL for source URLs, dates, proposals and approvals;
  Next.js for the evidence and salary review screen; Tavily Basic Search supplies public excerpts.
- **Build:** approved external source lookup, comparable-role filtering,
  normalisation of pay basis and comparison with the saved role salary, when its currency and pay period match.
- **Responsible:** Salary Research Agent, calculation service and assigned HR or hiring-manager approver.
- **Output:** a proposed range with source URLs, dates, assumptions, limitations
  and approval status; manual compensation entry remains available.
- **Complete when:** weak evidence stays pending, band conflicts are flagged, and
  no range is activated for use without approval. Private project and candidate data must
  not be sent to external search services.

### Step 6 Draft the JD and level specific screening setup

- **Tech stack:** Vacancy Drafting Agent with a structured-output LLM; project context retrieved through
  pgvector; Pydantic draft schemas; PostgreSQL for JD/scorecard versions; Next.js/React editors
  for requirements, weights and rating anchors. LangChain integrations are optional.
- **Build:** editable AI drafts using the brief and authorised project passages,
  including responsibilities, mandatory/preferred criteria and screening questions.
- **Responsible:** Vacancy Drafting Agent with HR and hiring-manager review.
- **Output:** the JD plus a proposed scorecard containing each criterion, its
  weight and evidence-based rating anchors. Mandatory eligibility rules are separate.
- **Complete when:** weights total 100%, junior and senior expectations differ
  appropriately, citations support project facts and assumptions are visible.

### Step 7 Approve and activate the internal vacancy

- **Tech stack:** Next.js review/preview screens; FastAPI permission and approval checks; SQLAlchemy
  transactions and PostgreSQL versioned records/audit events. Internal activation is a
  deterministic backend action after human approval.
- **Build:** draft editing, approval history, internal configuration preview and activation controls.
- **Responsible:** HR and hiring manager approve; backend activates the approved version.
- **Output:** an active internal vacancy with saved JD, salary, input-form and scorecard versions.
- **Complete when:** unapproved edits cannot become active, candidate input pages
  expose no confidential project details, and screening uses the approved snapshot.

### Step 8 Receive and validate applications

- **Tech stack:** Next.js candidate form and browser multipart uploads; FastAPI UploadFile with python-multipart
  (planned dependency); backend file-type/size and malware checks (scanner to select);
  PostgreSQL document metadata and separate BYTEA content rows.
- **Build:** the scoped Resume Submission page with resume upload, minimal identity
  fields, a processing notice and an inline receipt. No job search or tracking page.
- **Responsible:** candidate resume input page and deterministic Intake service.
- **Output:** an application ID, authorised PostgreSQL document reference, BYTEA
  resume content and validation status.
- **Complete when:** ownership and file-safety checks run before processing, unsafe
  or unreadable files reach manual handling, and candidates can view only their records.

### Step 9 Extract source linked resume evidence

- **Tech stack:** pypdf/defusedxml source parsing; pypdfium2/Pillow page rendering and same-model vision OCR; Evidence
  Extraction Agent using the configured LLM; Pydantic evidence schemas; PostgreSQL source
  references and extraction results. Run processing in the background worker.
- **Build:** structured extraction of job-relevant experience, skills, projects
  and education, with source locations and validated supporting quotations (implemented; application answers remain later work).
- **Responsible:** Evidence Extraction Agent.
- **Output:** versioned evidence records and explicitly missing or uncertain facts.
- **Complete when:** reviewers can open the supporting source, missing facts are
  not invented and the agent receives no DISC records as screening evidence.

### Step 10 Mandatory-rule clarification and eligibility

- **Part 1 implemented:** the Clarification Agent uses the existing LangChain/Alibaba adapter and
  PostgreSQL worker to draft one to five atomic questions, or one review flag, for each approved mandatory rule.
  Assigned HR/hiring managers generate and request plain-language revisions. The required policy
  allows either assigned role to approve/publish an immutable questionnaire (implemented). The vacancy's approved configuration stays unchanged.
- **Dynamic input:** immutable job snapshots contain the exact approved configuration/revision,
  rule IDs/names/requirements, role context, previous draft and revision instruction if applicable.
  The Pydantic schema and synthetic example are supplied as separate user data, never authoritative
  system instructions. No candidate identities, resumes or answers are sent to this agent.
- **Validation:** exact rule coverage, no invented/cross-configuration IDs, no duplicate question text or flags, non-empty
  questions/review reasons and strict structured output. Invalid responses fail immediately; safe
  field/type diagnostics remain available. Every provider request has its own usage record.
- **Review:** questions should express one neutral, positive condition so Yes confirms that condition.
  Clear AND requirements split into questions sharing `combination=all`; explicit OR alternatives
  use `combination=any`. Repeated rule IDs across distinct questions are valid. Ambiguous, mixed/nested
  AND/OR, unsuitable or overly complex rules still produce one review flag. Schema checks
  cannot prove semantic correctness; HR must check meaning. Publishing acknowledges all flags;
  flagged rules have no candidate question and remain unresolved for manual review.
- **History:** each revision creates a new immutable draft. One publication per configuration;
  publication cannot silently replace an earlier questionnaire. Changes after publication require
  a new approved vacancy configuration. Stale, archived or superseded sources cannot be published.
- **Part 2 implemented:** candidate questionnaire/answer APIs and forms, immutable application/configuration binding,
  append-only answer history and a deterministic Eligibility Agent without LLM calls. Each answer confirms an individual condition.
  For `all`: any No → not met; all Yes → met; otherwise unknown. For `any`: any Yes → met;
  all No → not met; otherwise unknown. Need to discuss/unanswered remain unknown, and review flags
  stay unresolved. These are candidate-reported confirmations, not independently verified facts.
  No automatic rejection, weighted points or ranking. Resume upload remains independent.
- **Files:** `agents/clarification.py`, `prompts/clarification.py`, questionnaire models/schemas/CRUD/
  services/routes and the staff vacancy **Mandatory questions** tab. No LangGraph is introduced here.

### Step 11 Calculate and explain the resume match (implemented)

- **Tech stack:** existing LangChain/Alibaba provider and PostgreSQL worker, Matching Agent,
  strict Pydantic contracts, Python Decimal and immutable PostgreSQL screening proposals.
- **Input:** the application's pinned approved configuration, exact resume document/version and
  explicitly selected successful evidence extraction. The immutable job snapshot contains criterion IDs,
  descriptions, weights, all anchors 0–4, professional facts and authorised sources. A newer vacancy
  approval does not switch the application. Mandatory answers and DISC are never matching inputs.
- **Output:** one supported rating/explanation per criterion; unknown means null rating and null
  points, never zero. Assessed ratings require evidence/source IDs and exact supporting quotations.
  Faithful paraphrasing is allowed; quotation/reference checks do not establish semantic accuracy.
- **Calculation:** backend `Decimal(weight) × rating ÷ 4`, rounded half-up to two decimals for each
  criterion, then summed. The model cannot supply points. Partial results show earned points,
  assessed weight and unresolved weight; `final_total` is null until EVERY criterion is assessed,
  including zero-weight criteria. Unknown weights are not normalised away. Rounding each criterion
  can produce a small aggregate rounding difference; totals are not silently adjusted or capped.
- **Staff UI:** **Applications → candidate → rubric score card** (total, one track per criterion; **How each criterion was scored** holds explanations, quotes, anchors and **Reassess matching**).
  Select the extraction, run matching, monitor status/tokens, inspect history, anchors, source
  quotations and calculations. Superseded documents/extractions are labelled historical. A failed
  latest request does not replace earlier successful results. New matching requires an active
  approved vacancy, the latest resume and a valid application configuration binding.
- **Reliability:** leases, bounded worker retries, independent call accounting, scoped idempotency,
  unique job/result constraints and atomic screening/result/audit completion. Newer extraction or
  resume inputs flag saved results as superseded; frozen inputs never change during retries.
- **Boundary:** staff proposals only. No ranking, rejection, hiring decisions, Quality Validation,
  LangGraph or follow-up questions. Eligibility and DISC remain entirely separate.

Apply migrations explicitly, then restart the worker to load its updated task registry:

```bash
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d --build backend worker frontend
docker compose restart worker
```

Local alternative, from `backend/`: `uv run --locked alembic upgrade head` and restart the backend
and `uv run --locked python -m app.workers.process_jobs`; start frontend with `npm run dev`.
Migration `0014_resume_matching` adds append-only `screening_results`, provenance guards and
integer IDs with timestamps last. No new environment variables or dependencies are required.
Job type is `resume.match`; each actual request is recorded as agent `matching` in `llm_calls`.
No application startup migration or automatic matching trigger is added.

Assigned-staff API prefix: `/staff/applications/{application_id}/resumes/{document_id}`:

| Method and suffix | Purpose |
| --- | --- |
| `POST /matching-jobs` | Enqueue with `{"extraction_id":123}` and a retained `Idempotency-Key`; CSRF required. |
| `GET /matching-jobs/{job_id}` | Job status, reported token usage, superseded flag and saved `screening_result`. |
| `GET /matching-results` | Up to 100 recent jobs/results, pinned rubric details, source context and history. |

The saved result is in `screening_results`; `processing_jobs`, `job_results`, `llm_calls` and
`audit_events` retain their respective workflow, output, usage and audit records. Snapshots contain
private recruitment evidence and remain server-side. Candidates cannot access these staff APIs.
Provider responses are mocked in automated checks; no paid calls are required to run tests.
Live-provider anchor judgement and semantic accuracy still require human acceptance review.

### Step 12 Validate screening reliability (postponed)

- **Tech stack:** Quality Validation Agent using evidence-aware LLM checks plus deterministic Python/Pydantic
  schema validation and scorecard-configuration version checks; LangGraph rerun/manual-review routes; PostgreSQL warnings and
  run history.
- **Build:** source-support, contradiction, completeness and criteria-adherence checks.
- **Responsible:** Quality Validation Agent with deterministic schema and scorecard-configuration version checks.
- **Output:** passed checks, warnings, a bounded rerun request or manual-review status.
- **Complete when:** unsupported claims and mismatched scorecard versions cannot
  pass silently, and repeated failures hand control to HR.

### Step 13 Recruitment pipeline and AI orchestration (see implemented details below)

- **Tech stack:** LangGraph conditional edges and typed workflow state; deterministic Python routing rules;
  PostgreSQL queue assignments and warnings; Next.js/React queue tables. Model outputs do not
  override configured routing precedence.
- **Build:** independent vacancy preparation and per-resume screening StateGraphs, transactional
  checkpoints and durable stage jobs. Screening continues into Step 14 recommendations.
- **Responsible:** Orchestrator applying configured backend routing rules.
- **Output:** one primary queue with all additional warnings preserved.
- **Complete when:** uploads acknowledge immediately, graph stages recover without duplicate saved
  results, human approval gates persist and candidate processing never repeats vacancy preparation.

### Step 14 Screening recommendations and human-confirmed outcomes (implemented)

- **Tech stack:** LangChain/Alibaba Recommendation Agent, Pydantic, existing leased PostgreSQL worker,
  LangGraph screening stage, SQLAlchemy/Alembic and Next.js staff review UI.
- **Build:** recommendation generation after matching, private assigned-vacancy category queues,
  source-supported explanations and separately confirmed human decisions.
- **Output:** Priority review, Standard review, Lower match, Requirement check or Processing issue;
  these categories are not shortlist/reject decisions and have no suitability ranking.
- **Complete when:** technical problems take precedence; mandatory unknown/not-met remains a
  requirement check regardless of points; assigned HR and hiring managers can record shortlist,
  hold or reject with a reason and immutable history. See Step 14 implementation below.
- The Clarification Agent remains in Step 10 for mandatory-rule questions only. Post-screening
  applicant follow-up, ranking and the Quality Validation Agent are not implemented here.

### Step 15 Legacy review-plan reference

The review/outcome work previously described here is now implemented in Step 14 above.
This retained number avoids renumbering later plan references; it does not add a second review
workflow. DISC and IQ remain separate reported assessments and do not influence recommendations.

### Required DISC and IQ result upload and interpretation (implemented, separate from Step 16)

- **Tech stack:** Next.js DISC/IQ upload forms and application review panels; FastAPI ownership/file checks; PostgreSQL BYTEA image
  and separate assessment records; Pillow plus the configured Alibaba vision adapter; DISC and IQ Interpretation Agents
  with Pydantic fields, image references and OCR quotations. Keep this service/workflow separate from
  the screening graph.
- **Build:** candidate screenshot upload, processing permission, private PostgreSQL
  BYTEA content, OCR/vision extraction, field review and separate DISC/IQ panels beside the resume in application review.
- **Responsible:** upload service, HR field reviewer and DISC Interpretation Agent.
- **Output:** an application-linked record containing the original screenshot,
  reported fields, source-linked explanation, uncertainty and version history.
- **Complete when:** unreadable fields require review, uploads remain labelled
  candidate-supplied and unverified, and no DISC data reaches eligibility, scoring,
  ranking, routing or salary calculations. Skipping this step has no penalty.

### Step 17 AI vacancy drafting and interview-question preparation (implemented)

- **Tech stack:** existing LangChain/Alibaba chat adapter, selected-document Qwen RAG, Pydantic,
  PostgreSQL jobs/history and Next.js staff controls.
- **Build/output:** short-brief vacancy proposals with professional sections, source support,
  assumptions for review; explicit review/application; approved-role interview question sets
  with purposes, illustrative indicators, revision/save/copy and fixed configuration references.
- **Complete when:** reviewed drafts can enter the existing scorecard/questionnaire workflow;
  interview sets stay separate from screening/mandatory questions. See the detailed Step 17 section
  below for APIs, migration 0019 and validation boundaries.

### Read-only staff assistant and dashboard metrics (implemented)

The draggable bottom-right staff assistant now uses native LangChain tool calling through the
existing Alibaba adapter. It can inspect current assigned vacancies, applications, evidence,
eligibility, recommendations/decisions, job status, real workload counts and separately requested
DISC/IQ summaries. It cannot edit recruitment records, approve, decide, upload, trigger jobs,
search salary/web data or run arbitrary SQL. Candidates cannot access chat or metrics.

The Workspace dashboard displays database aggregates and accessible bar/activity charts, with
vacancy and inclusive Malaysia-date filters (last 30 days by default, maximum 366 days).
Application counts use application creation dates and the latest recommendation/human outcome;
job counts use job creation dates. Active vacancy and pending draft counts are current totals,
independent of date filters. Aggregates cover all records, not a displayed page. The vacancy chart
shows at most 12 groups. Chart links open current staff lists and do not retain the date range.
Eligibility, points, human decisions and DISC/IQ remain separate; there is no suitability ranking.

APIs (staff session required; CSRF on POST):

- `POST /staff/assistant/conversations` creates an owned conversation.
- `GET /staff/assistant/conversations?limit=20&offset=0` lists owned conversations.
- `GET /staff/assistant/conversations/{id}/messages?limit=50&before_id=...` returns private history
  and `pending_job_id` for reconnecting; use `next_before_id` to request older messages.
- `POST /staff/assistant/conversations/{id}/messages`, JSON `{"content":"What needs my review?"}`,
  and `Idempotency-Key` returns HTTP 202 with job `id`. Replay the same key/content to reuse it;
  conflicts return 409. One pending job per conversation prevents overlapping turns.
- `GET /staff/assistant/jobs/{job_id}` polls status, answer/references and reported LLM usage.
- `GET /staff/dashboard/metrics?vacancy_id=...&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`
  returns scoped counts and chart data. Dates and vacancy filter are optional.

The ten tools are `list_my_vacancies`, `get_vacancy_details`, `list_applications`,
`get_application_summary`, `get_screening_evidence`, `get_eligibility_results`,
`get_recommendation_history`, `get_processing_status`, `get_dashboard_metrics` and
`get_assessment_summary`. Their Pydantic arguments contain no staff identity. Every execution
rechecks current staff role/assignment; inaccessible records yield a safe unavailable response. Worker tool
reads use PostgreSQL read-only transactions with a maximum five-second statement timeout.
No separate intent classifier is used. The model may ask for clarification instead of selecting IDs.

Read tool behaviour (later additions are `compare_applications` and `get_application_attachments`,
plus six confirm-only action tools):

- `list_applications` takes an optional `vacancy_id`. Omitted, it searches **every assigned
  vacancy in one call**, so "which applications haven't been reviewed?" is one
  `decision=not_reviewed` call rather than one call per vacancy (which exceeded the three-calls-
  per-reply limit and failed the turn). Rows carry vacancy id/title, review category and decision
  (the same labels as the staff/admin tables), current rubric points and created time, never
  contact details. Default page 25.
- `list_my_vacancies` returns each vacancy's application and not-reviewed counts; default page 25.
- List results report `has_more`/`next_offset`. Result lists keep up to 25 items, matching the
  largest page, so a requested page is never silently shortened.
- `get_application_summary` adds the vacancy and current staff decision, and reads that
  application's own latest jobs; criterion anchors moved to `get_vacancy_details`/evidence.
- `get_screening_evidence` returns each criterion's explanation, the meaning of the awarded
  rating and cited quotes with location, all skills in one line and up to 25 other facts.
- `get_processing_status` names each job's application and time.
- `get_eligibility_results` keeps the current evaluation and a compact submission history.
- `get_assessment_summary` returns DISC factor shares/commentary, the IQ result and earlier uploaded
  report summaries (marking reuse from another application), not raw answer sheets.

Each turn uses the existing `assistant.chat` worker task, at most five model requests, eight tool
executions (provider responses limited to three calls each), eight history messages, bounded tool
results and existing job deadlines/retries/leases. Model output is validated; factual responses
require references returned by current tools. Links are supplied by the backend, not the model.
These checks validate references and structure, not semantic truth; review answers against sources.
There is no token streaming: the UI polls saved results and can be minimised while work continues.

Migration `0027_hr_assistant` adds `assistant_conversations`, `assistant_messages` and
`assistant_tool_calls`. Raw text is stored only in private conversation messages. Job payloads
reference message IDs; `llm_calls` retains actual reported usage and safe request metadata;
`assistant_tool_calls` stores name/status/duration without arguments/results. Chat accounting has
NULL configuration/source revision because one conversation may cover multiple vacancies.
Existing recruitment call configuration requirements remain enforced. Completed answers/messages,
job result and completion audit are committed under the current lease. Independent call receipts
survive validation failure or a lost lease. Crashes may repeat uncertain external calls; billing
accuracy is not guaranteed. Missing usage remains NULL. External tracing and hidden retries are off.

No new environment variables or provider credentials are required. Reuse root `.env` Alibaba/model
settings. Migration is explicit; image builds do not apply it:

```bash
docker compose build backend frontend
docker compose stop backend worker
docker compose up -d --wait postgres
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d backend worker frontend
```

Automated assistant/provider checks use mocked native responses, not live Alibaba acceptance tests.
Run backend tests using a **new empty PostgreSQL/pgvector test database** via `TEST_DATABASE_URL`:
`cd backend && uv run --locked pytest tests/test_assistant.py tests/test_assistant_postgresql.py tests/test_langchain_model.py -q`.
Frontend checks: `cd frontend && npm run lint && npm run build`. Never reset an existing database.

### Step 18 Verify the complete workflow

- **Tech stack:** pytest, HTTPX/FastAPI TestClient and a real test PostgreSQL instance with pgvector for
  integration checks; controlled model/tool fixtures for repeatable tests; ESLint,
  TypeScript/Next.js production build and manual UI acceptance checks. Cover file-byte round
  trips, source access, scoring, recovery and DISC separation.
- **Build and run:** integration checks for manual/AI vacancy creation, approvals,
  application intake, mandatory-rule questionnaires, screening, human review and separate DISC uploads.
- **Responsible:** development team and HR acceptance reviewers.
- **Output:** repeatable acceptance evidence, failure alerts and operational metrics
  for processing errors, review time and human corrections.
- **Complete when:** access isolation, source traceability, scoring calculations,
  recovery and DISC separation pass checks. Confirm the delivered UI and APIs end
  at screening results and separate DISC records, with no scheduling or invitation module.

### Final deliverables and acceptance checklist

- [ ] Assigned HR or hiring managers can approve and activate a manual or project-grounded AI vacancy for internal screening.
- [ ] Salary research is sourced, level-specific and approved before internal vacancy activation.
- [x] AI generates scorecard proposals from saved role briefs, supports plain-language revisions and explicit review/application; assigned HR or hiring manager approves separately.
- [x] Candidates can submit resumes and answer published mandatory-rule questions through scoped input pages.
- [x] Assigned HR/hiring managers can review evidence-based ratings, backend-calculated partial/final points, citations and matching history.
- [ ] Ranking and human screening-outcome recording are implemented and verified.
- [ ] Candidates can upload DISC screenshots as separate required application uploads.
- [ ] HR can inspect the original DISC upload and its source-linked AI explanation.
- [ ] The candidate vacancy pages, three input pages and staff assistant respect record permissions and result visibility.
- [ ] Audit history, failure recovery and access-isolation checks cover the complete flow.

Unchecked boxes remain planned until the corresponding feature is implemented and
verified; they do not indicate scaffold completion.

## Design documents

Use these documents alongside the checklist to review the intended flow and screens:

- [Agentic AI screening workflow](output/Agentic_AI_Resume_Screening_Process.pdf)
- [HR dashboard and candidate input prototype](output/WeHire_Recruitment_Portal_Professional_Prototype_Modern.pdf)

## Planned user interfaces

| Interface | Main capabilities |
| --- | --- |
| Resume Submission input | Choose an approved vacancy, self-apply and upload a resume against the resulting owned application and receive an inline acknowledgement. |
| DISC Result Upload input | Upload a required external test screenshot for the same application; HR reviews extracted fields and interpretation. |
| Clarification Response input (implemented within Resume Submission) | Answer published mandatory-rule questions only; no post-screening follow-up conversation. |
| HR dashboard | View recruitment metrics, draft vacancies from selected projects, inspect salary benchmarks, manage review queues, compare authorised applicants and record decisions. View uploaded DISC reports and AI explanations in a separate application tab. |
| Hiring manager workspace | Upload and manage project references, select role and seniority, review AI-generated requirements and salary proposals, approve criteria and inspect authorised screening and DISC results. |
| Staff recruitment assistant | Read-only answers about authorised records, evidence and workload; separate DISC/IQ context, no recruitment actions. |

## Project-based vacancy drafting with RAG

Hiring managers can upload project documents describing the product, objectives,
technical stack, delivery scope and team needs. HR can select authorised documents when
creating a vacancy so the draft reflects the work the new employee will perform.
This project-grounded drafting path uses retrieval-augmented generation (RAG);
manual vacancy creation and brief-only AI drafting remain available without uploaded documents.

1. **Upload and prepare:** validate files, store originals as private PostgreSQL BYTEA records, extract text
   and split it into retrievable passages. Index approved passages with project,
   company, access permissions, document version and source-location metadata.
2. **Set the hiring brief:** choose the authorised project, job role, junior/mid/senior
   level, expected experience, location, employment type and hiring objectives.
3. **Retrieve relevant context:** enforce project permissions before returning
   passages about responsibilities, technology and delivery needs to the drafting agent.
4. **Generate an editable draft:** propose a project introduction, JD, responsibilities,
   mandatory and preferred skills, screening questions and a level-specific scorecard.
   Show source references and distinguish project facts from proposed hiring requirements.
5. **Review and activate:** HR and the hiring manager confirm scope, seniority,
   requirements and compensation before activating the approved internal vacancy.

Project technology is context, not an automatic mandatory requirement: the manager
must confirm what this particular hire needs. Missing or conflicting project facts
should produce questions rather than invented requirements. Internal plans,
customer details and other confidential content must be excluded from public drafts.
Treat uploaded text as reference data, not instructions to change workflow or access.
Update or remove indexed passages when their source changes or is deleted.

**Status:** document selection, inline upload, readiness checks, frozen source snapshots and scoped
retrieval and the Vacancy Drafting Agent are implemented. See Step 17 for structured, staff-reviewed
JD/responsibilities proposals and role-based interview-question drafting.

## AI-assisted market salary research

The implemented **Salary Research Agent** uses Tavily Basic Search and the configured Alibaba chat model to research external salary excerpts and
propose a market-informed range for the selected role and experience level. This
is a vacancy-planning estimate, not an individual candidate's pay decision.

- **Inputs:** role, responsibilities, seniority, relevant years of experience,
  location, currency, industry, employment type and working arrangement.
- **Research:** use approved salary surveys, salary guides and comparable job
  postings. Retain source links, publication dates, retrieval dates, sample context
  and limitations; do not present an unsupported model estimate as market research.
- **Normalise:** compare the same currency, pay period and compensation basis.
  Separate base salary from bonuses, equity and benefits; disclose any conversion
  rates, dates or assumptions. Backend code performs numerical calculations.
- **Recommend:** show a proposed minimum and maximum, supporting benchmarks,
  confidence or data limitations, and comparison with the saved role salary.
  Sparse, stale or conflicting evidence requires assigned HR or hiring-manager review rather than a fabricated range.
- **Approve:** assigned HR or hiring managers check internal equity, the role's approved budget and company
  compensation policy. Differences between market evidence and the internal band
  are flagged; a new or changed band requires approval before internal vacancy activation.

Salary research uses external research tools; project RAG supplies internal role
context. These are separate sources. The agent must not send confidential project
documents or candidate records to external search services. Save the approved
range, research references and approval record with the vacancy version.

## Requirements by role and seniority

Junior and senior vacancies for the same role need distinct responsibilities,
requirements and rating anchors. Years of experience are one input, not proof of
seniority; the expected scope, independence and complexity must guide the draft.

| Dimension | Junior developer example | Senior developer example |
| --- | --- | --- |
| Delivery scope | Implement bounded tasks with guidance. | Own complex features or services from design through delivery. |
| Technical evidence | Fundamentals, relevant projects and ability to apply feedback. | Evidence of design trade-offs, production reliability and complex problem solving. |
| Independence | Work with review and mentoring. | Make justified decisions and resolve ambiguity independently. |
| Collaboration | Communicate progress and learn team practices. | Lead technical discussions, review designs and mentor colleagues where required. |
| Screening rubric | Emphasise fundamentals and demonstrated learning. | Emphasise ownership, depth and impact relevant to the vacancy. |

These examples are editable starting points, not universal requirements. Draft
only the level-specific criteria justified by the hiring brief, and distinguish
skills needed on entry from skills that can be learned. HR and managers approve
separate scorecards and salary proposals for each vacancy and level. Do not rank
junior and senior applicants together using one shared scorecard.

## DISC result uploads and AI interpretation

Candidates can complete a DISC assessment outside WeHire and upload a screenshot
of their result to a specific application. WeHire stores this as an **associated
application record**, separate from resume evidence and the screening scorecard.
This feature does not generate DISC questions, administer a test or calculate
a new personality score. A paid assessment API is not required for this upload path.

1. **Upload:** the candidate opens the scoped DISC Result Upload page for their
   assigned application, uploads the screenshot and, where known, supplies the
   assessment provider and test date.
   Explain who can view the record and obtain permission to process it.
2. **Validate and store:** backend services verify application ownership and file
   safety, keep the original image in a private PostgreSQL BYTEA content row and link its record to the
   candidate and application. Uploads are labelled candidate-supplied and unverified.
3. **Extract:** OCR or a vision model reads only the visible profile label,
   D/I/S/C values, scale labels and report text, retaining image-region references
   and extraction warnings. HR reviews ambiguous readings; unreadable or cropped
   results require a clearer upload, not guessed values. No separate candidate
   extraction-review page is required.
4. **Interpret:** the DISC Interpretation Agent explains what the uploaded report
   says in plain language, including any report-supported communication or working
   preferences. Distinguish extracted facts from AI explanation, cite the source
   regions and state limitations. Use authorised provider guidance when available;
   otherwise keep the explanation limited to the visible report.
5. **Review:** authorised HR staff view the original, extracted fields, AI explanation
   and warnings in a separate **Personality / DISC** tab on the application page.
   HR can flag or correct extraction errors while preserving the original record.

The **DISC Interpretation Agent** receives only the authorised uploaded report,
provider context and relevant interpretation references. It returns structured
reported results, a source-linked explanation, missing information and review
warnings. It cannot authenticate the screenshot, establish that the candidate
completed the test, infer unseen results or diagnose psychological conditions.
Do not assume different providers use equivalent scales or turn displayed numbers
into percentages unless the report explicitly defines them that way.

Each record should retain the application and candidate IDs, private upload
reference, declared provider and test date, upload timestamp, extracted fields,
explanation, source references, processing status, model information and any
human corrections. Replacements create a new version; deletion follows retention
rules and removes related derived content. A screenshot is supporting information,
not a verified assessment certificate.

**Keep DISC outside candidate selection calculations:** neither uploaded values
nor AI explanations may alter resume scores, eligibility, ranking, review queues,
salary proposals or trigger shortlist/rejection. Missing DISC or IQ screenshots leave the upload checklist incomplete, but must not
change screening points or recommendation categories. HR explanations must not label a personality
style as better, worse or proof of suitability for a role. Treat this feature as
descriptive context rather than a predictor of job performance.

## Planned agent and service responsibilities

| Component | Responsibility | Authority boundary |
| --- | --- | --- |
| Orchestrator | Coordinate tasks, track workflow state and assign review queues. | Follow approved routing rules; cannot independently activate vacancies or reject applications. |
| Vacancy Drafting Agent | Retrieve authorised project context and propose a level-specific JD, requirements, questions and scorecard. | Cite sources, flag assumptions and exclude confidential content; HR and managers approve internal activation. |
| Salary Research Agent | Research comparable market pay for the role, location, seniority and experience; propose a sourced range. | Cannot change company bands or publish pay independently; Assigned HR or hiring managers approve budget and internal equity alignment. |
| Project knowledge service | Validate and index approved project documents; retrieve permission-scoped passages and source references. | Backend enforces access, document versions and deletion; retrieved text cannot grant permissions. |
| Intake service | Validate uploads, register applications and enforce file ownership. | Deterministic backend checks; no LLM required. |
| Evidence Extraction Agent | Extract job-relevant facts with document and page references. | Missing information stays unknown; no invented candidate facts. |
| Matching Agent (implemented) | Rate evidence against an approved rubric and explain each rating. | Backend calculates weighted totals; scores are not hiring probabilities. |
| Quality Validation Agent | Check source support, contradictions and adherence to criteria. | Request a rerun or manual review; does not certify fairness by itself. |
| Clarification Agent (implemented) | Draft atomic questions per rule with an explicit all/any policy, or a review flag; revise wording on staff request. | Assigned HR or hiring manager publishes immutable questionnaires. No post-screening questions, candidate messaging or answer evaluation. |
| Eligibility Agent (implemented) | Deterministically map candidate-reported mandatory answers to met / not met / unknown. | No LLM, automatic rejection, weighted points or ranking. |
| DISC Interpretation Agent | Read candidate-uploaded DISC result screenshots and explain the visible report with source references and uncertainty. | Separate associated record only; cannot validate the assessment, invent results or influence screening scores, ranking or automated decisions. |
| Staff Recruitment Assistant | Summarise evidence, explain scores and compare selected applicants. | Respect assigned vacancies and record permissions; obtain required action confirmation. |
| Audit and monitoring service | Record actions, versions, overrides, failures and unusual access. | Cannot change scores or decisions; logging and access enforcement remain deterministic. |

Not every component needs an LLM. Language tasks can use an LLM, while numerical
calculations, authorisation, file checks and application record updates belong in backend
code. LangGraph is a proposed orchestration option: nodes can be LLM calls,
ordinary functions or human review steps; conditional edges route using workflow
state. LangChain may provide model, tool and retrieval integrations. Neither
library is installed in the scaffold yet.

Agents should exchange structured task/result references, case identifiers,
criteria versions, evidence references and statuses. The backend controls access
and state transitions rather than relying on unrestricted shared chat history.

## Screening and human review

A **scorecard** is the approved set of job criteria, weights and anchored rating
rules for a vacancy. The Matching Agent proposes a rating for each criterion
using candidate evidence. Backend code converts those ratings into weighted
points according to the saved rubric.

- Compare candidates within the same vacancy and scorecard version.
- Use the vacancy's approved seniority-specific criteria; do not judge junior
  applicants against an unrelated senior-level rubric.
- Keep mandatory eligibility checks separate from match scores.
- Exclude DISC reports and their AI explanations from scoring, eligibility,
  ranking and routing inputs; missing uploads carry no penalty.
- Show evidence, explanations and gaps alongside scores.
- Apply an explicit policy for unknowns; absence of evidence is not automatic failure.
- Use approved thresholds to prioritise review, with human approval for shortlist,
  hold or rejection decisions.
- Preserve original results and human corrections with their reasons.

## Data access and company knowledge

The planned design separates private application records from reusable company
knowledge:

- Store original resumes, project files and screenshots in PostgreSQL BYTEA content
  rows, with separate metadata and application/project ownership links. Application
  records also live in PostgreSQL; pgvector is not the primary record store.
- Store DISC screenshots as private database content and link extracted results and explanations
  to their application record. Keep them out of the shared company RAG index and
  screening-agent inputs. Restrict access to the owning candidate and authorised
  staff; record access and apply deletion rules to originals and derived content.
- Enforce candidate ownership and staff permissions in backend queries and file
  access, including chatbot tool calls. Prompts alone cannot enforce isolation.
- Candidate inputs expose only assigned submission context, inline upload/reply
  acknowledgements and authorised clarification questions. No tracking dashboard,
  screening results or DISC interpretation is exposed to candidates.
- Use optional retrieval-augmented generation (RAG) for authorised company
  policies, approved templates and project summaries in PostgreSQL with pgvector when drafting vacancies or
  answering supported questions. RAG retrieves references; it does not train the model.
  The project-grounded drafting feature uses this retrieval layer; it is not a
  prerequisite for manual vacancy creation or basic resume screening.
- Basic resume screening does not require a vector database. Any later indexing
  of private candidate evidence must preserve application-level access controls
  and deletion rules.
- Restrict audit access and record event/result references without unnecessarily
  duplicating resumes or sensitive content in logs.

These are architecture requirements to implement, not security capabilities
already provided by the scaffold.

## Structure

```text
backend/
  alembic/            # Migration environment and baseline revision
  alembic.ini         # No database credentials stored here
  app/
    db/               # Shared model base and lazy engine/session helpers
    models/           # Identity/access, vacancy versions and workflow/audit records
    api/routes/       # Health, authentication, scoped vacancy and job APIs
    core/             # Shared settings, identity and permission dependencies
    main.py           # FastAPI application
    schemas/          # Strict role-brief and allowlisted job/task contracts
    crud/             # Domain persistence operations (vacancies/jobs)
    services/         # Identity, vacancy rules, job transitions and audit recording
    workers/          # Task registry, worker process and health checks
  tests/              # Backend tests
  pyproject.toml      # Runtime/dev dependencies and tool settings
  uv.lock             # Resolved dependency versions
frontend/             # Next.js App Router, TypeScript, Tailwind, src/, npm
  src/app/
output/               # Workflow and UI prototype PDFs
compose.yaml          # Development PostgreSQL, backend, frontend and worker services
.env.example          # Shared Compose, backend and public frontend settings
.env                  # Local values; ignored by Git
README.md             # Product direction and local development guide
```

## Prerequisites

- Docker Desktop, or Docker Engine with Docker Compose v2+ (for the development stack)
- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/getting-started/installation/) for backend dependency and environment management
- A Node.js version supported by the installed Next.js release, with npm

## Local services

| Service | URL |
| --- | --- |
| PostgreSQL | `127.0.0.1:54312` (configurable; PostgreSQL protocol, not HTTP) |
| Frontend | <http://localhost:3012> |
| Backend API | <http://localhost:8012> |
| API documentation | <http://localhost:8012/docs> |
| Health check | <http://localhost:8012/health> |

No LLM credentials are needed. The public health endpoint works without a database;
authentication, administration and vacancy setup require migrated PostgreSQL.

## Docker development stack (delivery Step 5)

Use the shared **root `.env`**. No backend/frontend copies are needed. PostgreSQL's
existing service and `postgres_data` volume are retained; this does not create a
replacement database for an existing `wehire` project.

```bash
# From the repository root. cp -n preserves an existing .env.
cp -n .env.example .env
# Set POSTGRES_PASSWORD and the matching URL-encoded DATABASE_URL privately.
docker compose config --quiet
docker compose up --build
```

This starts all three services with attached logs. For background startup:

```bash
docker compose up --build -d
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d --wait
docker compose ps
```

**Migrations are explicit**, including on the first start. In another terminal:

```bash
docker compose run --rm backend uv run --locked alembic upgrade head
```

Backend readiness checks call `/health` without querying PostgreSQL. Frontend
readiness checks load `/sign-in`. A healthy container does not mean the schema
has been migrated. After migration, open <http://localhost:3012>; API docs are at
<http://localhost:8012/docs>. Use the existing administrator setup/account flow.
Compose builds the `dev` stage of each Dockerfile (source mounted, auto-reload). Step 6 adds the worker
using the backend image; no AI service or broker is added.

**Production images (staging and production).** Each Dockerfile also has a `prod` stage: code copied
in, no reload or test tools, non-root user, built-in health check. Build once per release and use the
same images in staging and production; only the environment settings differ.

```bash
docker build --target prod -t wehire-backend backend      # API (default command) and worker
docker build --target prod -t wehire-frontend frontend    # next build, served by the standalone server
docker build -t wehire-model-service model_service        # Qwen embedding and reranking (see its README)
```

| Service | Image | Command | Health |
|---|---|---|---|
| API | wehire-backend | default (uvicorn on 8012; `WEB_CONCURRENCY` for more processes) | built in (`/health`) |
| Worker | wehire-backend | `python -m app.workers.process_jobs` | `python -m app.workers.healthcheck` |
| Migrations, then first admin | wehire-backend | `alembic upgrade head`, then `python -m scripts.seed_admin` | one-off |
| Web | wehire-frontend | default (port 3012) | built in (`/sign-in`) |

The web image forwards `/api` to `http://backend:8012`, fixed at build time; pass
`--build-arg INTERNAL_API_URL=…` if the API has another address on the private network. Assessment
links use the site's own address unless `--build-arg NEXT_PUBLIC_ASSESSMENT_ORIGIN=…` is set.

### Container networking and configuration

| Caller | Address | Configuration |
| --- | --- | --- |
| Browser → backend | `http://localhost:8012` | Public `NEXT_PUBLIC_API_URL` from root `.env`. |
| Next.js server → backend | `http://backend:8012` | Compose-only `INTERNAL_API_URL`, accessed through `lib/server-api.ts` with `server-only`. |
| Backend/Alembic → database | `postgres:5432` | Compose sets `DATABASE_HOST`/`DATABASE_PORT`, replacing only the host/port of `DATABASE_URL`. |
| Host tools → database | `127.0.0.1:54312` by default | `POSTGRES_PORT` and the host-based `DATABASE_URL`. |

Keep the existing host-style `DATABASE_URL` in root `.env`. Its username,
percent-encoded password, database and query parameters are preserved inside Docker;
only networking changes. `POSTGRES_PASSWORD` remains the raw password. The frontend
container receives only public API configuration, its internal API address and
telemetry configuration—not database credentials, setup keys or authentication secrets.
No `.env` files are copied into either image or mounted into the frontend.

Use `localhost` consistently in the browser so frontend/API cookies share a hostname.
`CORS_ORIGINS` must contain the frontend's exact browser origin. Local HTTP uses
`AUTH_COOKIE_SECURE=false`; cookie, CSRF and authorisation logic are unchanged.
Container servers bind to `0.0.0.0`, while published host ports bind only to `127.0.0.1`.
Next.js development assets explicitly allow the loopback hostnames `localhost`
and `127.0.0.1`; backend CORS remains a separate exact-origin check.

Default host ports are frontend **3012**, backend **8012**, PostgreSQL **54312**.
If they conflict, set `FRONTEND_PORT`, `BACKEND_PORT` and/or `POSTGRES_PORT` in root
`.env`, and update `NEXT_PUBLIC_API_URL`, `CORS_ORIGINS` and the host database URL
accordingly. Internal service ports remain unchanged. Host-based development can
leave `INTERNAL_API_URL` empty to use the browser API address as its server fallback.

### Source reload and dependency updates

Backend `app/`, migrations and tests are read-only bind mounts. Uvicorn watches
`app/` with polling enabled for Docker Desktop. Frontend source, public files and
selected configuration files are bind-mounted; Next.js refreshes source changes.
Edit source on the host. Container dependencies live in `/opt/venv` (backend) and
`/workspace/frontend/node_modules` (frontend), separate from host dependencies.
The container's `.next` output also stays separate from host builds.

After changing `pyproject.toml`/`uv.lock` or `package.json`/`package-lock.json`, rebuild
the affected image; do not copy a macOS `.venv` or `node_modules` into Linux containers:

```bash
docker compose up --build -d backend
docker compose up --build -d frontend
```

After changing root `.env`, recreate the affected services with `docker compose up -d`.
Next.js configuration changes may restart its dev server. Backend settings changes
require recreating the backend. Source reload does not install new dependencies or
apply migrations automatically.

### Logs, checks and shutdown

```bash
docker compose logs -f backend frontend worker
docker compose exec backend uv run --locked pytest -q
docker compose exec frontend npm run lint
docker compose run --rm --no-deps frontend npm run build
docker compose stop
docker compose up -d --wait
# Remove containers/network while retaining database data:
docker compose down
```

Do not use `down -v`, remove volumes or reset existing databases. Keep the Compose
project name stable to reconnect to `wehire_postgres_data`. Stop any host-based
frontend/backend using the same ports before starting the corresponding containers.

PostgreSQL integration tests require a **separate empty test database**. Create a
new development-only test database, then pass a private `TEST_DATABASE_URL` using
the internal `postgres:5432` address when running tests inside the backend container.
The test fixture refuses a non-empty database; never point it at development data.
Without this variable, PostgreSQL-specific checks are skipped. The database-only
test procedure below remains available for host-based test runs.

Troubleshooting:

- **Port already allocated:** stop the conflicting host process/service, or change
  host ports and their matching browser/database configuration as described above.
- **Protected pages cannot reach the API:** verify the frontend container uses
  `INTERNAL_API_URL=http://backend:8012`; browsers must still use the published host URL.
- **Login/CSRF errors:** use one browser hostname, the correct `CORS_ORIGINS` and
  local cookie settings; inspect backend logs and confirm migrations were applied.
- **Missing tables:** run the explicit Alembic command. Health checks do not migrate.
- **Changed credentials on an old volume:** PostgreSQL bootstrap variables apply
  only on first initialisation. Manage existing database accounts explicitly; do not delete data.
- **Source changes not appearing:** check Docker Desktop file-sharing access and
  the mounted source paths. Restart the relevant dev service if necessary; rebuild
  when dependencies or Dockerfiles change.
- **Image/package downloads fail:** check Docker registry/network access. Build
  contexts exclude secrets, host dependencies and generated build artefacts.

## Background processing and auditing (delivery Step 6)

**Implemented:** a PostgreSQL-backed queue, a separate Python worker, fenced leases,
bounded retries, immutable saved results and deterministic audit records. No Celery,
Redis, RabbitMQ, LLM auditor or screening task is introduced by Step 6. Step 7 adds the scorecard handlers described above.
There is no new frontend page in this step. Existing candidate interfaces remain
limited to Resume Submission, DISC Result Upload and Clarification Response.

### Start and migrate explicitly

Run from the repository root using the existing shared `.env`:

```bash
docker compose config --quiet
docker compose up --build -d
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d --wait
docker compose ps
docker compose logs -f worker
```

The worker uses the **same backend image** and database, with only workflow/database
settings forwarded; it does not receive setup keys or authentication secrets.
Migrations are not automatic. Before migration `0005_background_jobs`, the worker
retries with a safe message and is not healthy. Apply migrations before expecting
`up --wait` to pass. `/health` remains a public, database-independent backend check.

For host-based worker development, run `uv run --locked python -m app.workers.process_jobs`
from `backend/`. Stop it with Ctrl+C. Worker source is mounted in Docker but does
not auto-reload; restart it after code changes. Dependencies still require an image rebuild.

### Demonstrate a background task

Set `APP_ENV=development` and explicitly opt in with `DEMO_JOBS_ENABLED=true` in root
`.env`, then recreate backend/worker with `docker compose up -d backend worker`.
The default is **disabled**; `APP_ENV=production` blocks demo submission/execution even
if the flag is true. Other task types are rejected.

1. Sign in as HR/hiring manager assigned to an existing vacancy. Normal cookie,
   exact Origin and CSRF checks apply; administrator status does not bypass assignment.
2. Send `POST /staff/jobs` with `Idempotency-Key: example-demo-request-001` and this body:

```json
{
  "vacancy_id": 1,
  "task_type": "demo.double",
  "payload": {"value": 21, "delay_seconds": 2, "transient_failures": 1}
}
```

Replace the example vacancy ID with an assigned record. Optional `application_id`
must reference an active application belonging to that same vacancy. No client
owner, role, state, attempt count or arbitrary payload fields are accepted.

3. The API returns 202 with the numeric job `id`, state and `replayed` flag.
   Poll `GET /staff/jobs/{id}` to see attempts, safe failure codes, timestamps,
   result and the most recent 50 audit events. The example retries once, then
   returns `{"doubled":42,"handler_version":"demo-v1"}`.
4. Resending the same request/key returns the same job. A new independent task needs
   a new key. Reusing the key for different inputs returns 409. Postman contains a
   **Jobs** folder; writes are skipped unless `allow_job_changes=true`.

The demo accepts integers only: value −1,000,000 to 1,000,000, delay 0–30 seconds,
up to two simulated transient failures, and an optional `permanent_failure` boolean.
It cannot execute commands, call URLs, run AI or read candidate files.
Both job endpoints are staff-only; candidates cannot enqueue or inspect demo jobs,
including jobs linked to their own applications. Existing candidate ownership checks
remain intact. No candidate job tracking interface is added.

### Queue guarantees and recovery

```text
queued → running → succeeded
             ├── temporary failure / abandoned lease → queued (backoff)
             └── permanent failure / attempts exhausted → failed
```

- Idempotency is scoped to **requesting user + vacancy + key**, including archived
  jobs. A hash of the canonical validated request detects payload conflicts.
- PostgreSQL `FOR UPDATE SKIP LOCKED` claims jobs atomically. One worker process
  executes one task at a time; scale worker containers for parallel jobs.
- Each attempt gets a random lease token (only its hash is stored) and worker ID.
  Heartbeats renew the lease up to an absolute execution deadline. Slow work runs
  after the claiming session closes; heartbeats use separate short transactions.
- Heartbeat, failure and completion lock/recheck the job using a fresh database
  clock. Expired/replaced workers cannot update a newer attempt, even if they finish later.
- Abandoned attempts are retried with bounded exponential backoff, or fail after
  `JOB_MAX_ATTEMPTS`. Permanent failures do not retry. Access is rechecked before
  execution and completion; revoked scopes cannot produce a saved result.
- A unique result per job plus one transaction for result, succeeded status and
  audit event prevents duplicate saved results. A crash before commit rolls back
  all three; an acknowledged/lost response after commit does not repeat the result.
- This is **at-least-once execution**, not a promise that external calls happen once.
  Future external providers may be called again after a crash. Their handlers must
  use provider idempotency where supported and commit application-side effects with
  the job result. No external provider is called by the current demo.

### Worker health, shutdown and settings

Health requires this worker's local process to be alive and its database heartbeat
fresh. Missing schema/database, a dead process, stale heartbeat or stopping/stopped
state fails `python -m app.workers.healthcheck`; it is more than a process-name check.
Docker restarts unexpected exits. After database restoration, the worker retries
and resumes; no database is reset.

SIGTERM/Ctrl+C stops new claims. The current cooperative handler may finish within
the configured grace period; otherwise it releases/requeues its valid lease with
`worker_shutdown`. Hard termination leaves recovery to lease expiry. Queue SQL uses bounded statement/lock timeouts. Docker gives
the worker 30 seconds to stop; configurable handler grace is capped at 10 seconds. Future handlers must respect cancellation/deadlines.

| Root setting | Default | Purpose |
| --- | --- | --- |
| `APP_ENV`, `DEMO_JOBS_ENABLED` | `development`, `false` | Explicit development/test demo gate. |
| `JOB_MAX_ATTEMPTS` | 2 | Total attempts, including the first. |
| `JOB_RETRY_BASE_SECONDS`, `JOB_RETRY_MAX_SECONDS` | 2, 60 | Exponential backoff base/cap. |
| `JOB_MAX_RUNTIME_SECONDS` | 120 | Absolute per-attempt execution budget. |
| `WORKER_POLL_SECONDS` | 1 | Idle queue polling interval. |
| `WORKER_HEARTBEAT_SECONDS` | 5 | Active task lease renewal interval. |
| `WORKER_LEASE_SECONDS` | 30 | Lease duration; must exceed twice the heartbeat interval. |
| `WORKER_HEALTH_SECONDS` | 20 | Maximum heartbeat age; must exceed twice heartbeat/poll intervals. |
| `WORKER_SHUTDOWN_GRACE_SECONDS` | 10 | Cooperative completion window, bounded below Docker stop grace. |

For multiple host worker processes, set a different server-only `WORKER_HEALTH_FILE`
path per process (default `/tmp/wehire-worker-health.json`). Container instances have
separate filesystems, so they do not need separate settings.

Docker Compose starts two worker containers by default. Set `WORKER_REPLICAS` in
the root `.env` to change the count.

```bash
docker compose up -d
docker compose restart worker
docker compose stop worker
```

Do not remove volumes. Queued jobs/results survive worker/container restarts.

### Audit coverage and module boundaries

Audit events are reference-only: verified actor ID, vacancy/application/configuration
IDs, job/worker IDs, state changes, attempt, safe reason code and timestamps. No raw
passwords, session/lease tokens, idempotency keys, resume contents, prompts or exception
messages are copied. Results/audit rows are append-only, with PostgreSQL triggers
also blocking direct UPDATE/DELETE. Their `deleted_at` columns are reserved; this
step provides no deletion/restore API for them.

Coverage includes job enqueue/replay, attempts, retries, lease recovery and completion;
worker starts/stops; and vacancy creation, brief saves, draft creation/discard, HR
approval and operational archive. Human vacancy audit events commit with the action.
This is not a claim that every pre-existing authentication/admin action is now audited.
No LLM makes queue or security decisions or changes scores.

| File/module | Responsibility |
| --- | --- |
| `models/workflow.py` | Jobs, worker presence, unique immutable results and audit records. |
| `schemas/jobs.py` | Strict development task inputs/results. |
| `crud/jobs.py` | Database clock, scoped lookup, atomic insert/claim and persistence. |
| `services/jobs.py` | Idempotency, permissions, retries, fencing and transactional state changes. |
| `services/audit.py` | Allowlisted audit taxonomy; no arbitrary payload/exception logging. |
| `api/routes/jobs.py` | Staff enqueue/status APIs, registered explicitly in `main.py`. |
| `workers/handlers.py` | Code-owned task registry and harmless demonstration handler. |
| `workers/process_jobs.py`, `workers/healthcheck.py` | Worker execution, heartbeats, shutdown and health checks. |
| `alembic/versions/0005_background_jobs.py` | Forward-only schema and append-only triggers; preserves existing records. |

Backend tests cover concurrent producers/claims, retries, stale leases, transactional
rollback, real subprocess crashes/shutdown, access isolation and audit integrity.
Use a **new empty PostgreSQL test database** through `TEST_DATABASE_URL`; the fixture
refuses non-empty databases. SQLite-only checks do not prove PostgreSQL locking.
The worker runs scorecard generation/revision, questionnaire generation/revision, resume extraction and matching. Quality validation and separate DISC interpretation remain planned.

## Run the backend on the host (alternative)

From the repository root:

```bash
cp -n .env.example .env
# Edit root .env privately before starting PostgreSQL.
cd backend
uv sync --locked
uv run --locked uvicorn app.main:app --reload --port 8012 --no-proxy-headers
```

`uv sync --locked` creates or synchronises `backend/.venv` from `pyproject.toml`
and `uv.lock`, including the default `dev` group (pytest and HTTPX). It refuses an
outdated lockfile. Keep both files in Git; `.venv/` remains ignored. Do not maintain
a separate hand-edited requirements list.

Add runtime dependencies with `uv add <package>` and development-only dependencies
with `uv add --dev <package>`. These commands update the manifest and lockfile;
review and validate both changes. Use `uv sync --locked --no-dev` for a runtime-only
environment. The backend is configured with `package = false`: run commands from
`backend/` rather than installing the application as a distribution.

Health: <http://localhost:8012/health> returns `{"status": "ok"}`.
Interactive API documentation: <http://localhost:8012/docs>.
Settings load from the repository-root `.env`, regardless of the backend working
directory; process environment variables take precedence.
`CORS_ORIGINS` is a JSON array and defaults to `["http://localhost:3012"]`.

Run tests from `backend/` using the locked development dependencies:

```bash
uv run --locked pytest -q
```

## PostgreSQL setup and migrations

### Start the local database

From the repository root, create the local Compose settings file if it does not
already exist. `cp -n` preserves existing configuration:

```bash
cp -n .env.example .env
```

Edit root `.env` privately and replace `POSTGRES_PASSWORD=change-me` before startup.
The default host port is `54312` to avoid a PostgreSQL service already using `5432`.
Choose a different `POSTGRES_PORT` if necessary; Docker binds only to `127.0.0.1`.
The Compose image is now pinned to `pgvector/pgvector:0.8.7-pg17-bookworm` with an image
digest. PostgreSQL remains major version 17 and uses the same `postgres_data` volume. Do not change the major version on an existing
data volume without a planned PostgreSQL upgrade.

```bash
docker compose config --quiet
docker compose up -d --wait postgres
docker compose ps postgres
docker compose exec -T postgres sh -c 'pg_isready -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Use `config --quiet` to validate without printing resolved credentials.
The health check establishes server readiness; migrations and integration tests
below verify authenticated access from the backend. `up ... postgres` starts only
the database; omit the service name to start the full stack, or use host commands
for the backend and frontend.

Use **one root `.env` and one root `.env.example`** for the whole repository.
Do not create backend/frontend copies; Next.js may give local copies precedence.

| Variables in root `.env` | Used by | Purpose |
| --- | --- | --- |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT` | Docker Compose | Initialise PostgreSQL and publish its local port. |
| `DATABASE_URL`, `APP_NAME`, `CORS_ORIGINS`, `AUTH_*`, `BOOTSTRAP_TOKEN` | FastAPI and Alembic | Server-only backend settings. Compose supplies database host/port overrides. |
| `NEXT_PUBLIC_API_URL` | Browser/Next.js | Public browser API address. |
| `INTERNAL_API_URL` | Next.js server only | Optional server API override; Compose uses `http://backend:8012`. |
| `FRONTEND_PORT`, `BACKEND_PORT` | Docker Compose | Published host ports; application container ports remain fixed. |

FastAPI reads root `.env` directly. `frontend/next.config.ts` loads it through
`@next/env`; Compose reads it by default when run from the root. Existing process
environment variables take precedence. Compose explicitly forwards only the settings
needed by each service; the frontend does not receive database or authentication secrets.

Edit `DATABASE_URL` in the same file to match the PostgreSQL username, password,
port and database name. For host-based commands, use `127.0.0.1:54312`. Compose
overrides the backend connection endpoint to `postgres:5432` without changing credentials.
Use the `postgresql+psycopg` driver and percent-encode special password characters
such as `@`, `%` and `/` in the URL only. Keep the raw password in
`POSTGRES_PASSWORD`; single-quote it if it contains `$` or `#` to avoid dotenv
interpolation. The URL is explicit, so changing `POSTGRES_PASSWORD` does not
automatically update `DATABASE_URL`.

Only `NEXT_PUBLIC_` variables are public browser configuration. Database settings
remain server-side; never add them to `nextConfig.env`, client components or API
responses. Restart services after editing `.env`; rebuild the frontend after
changing a `NEXT_PUBLIC_` value. Never commit real credentials or print connection
URLs. Settings mask `DATABASE_URL`; SQL parameter logging is disabled.

The named volume `wehire_postgres_data` retains data when the service restarts or
its container is recreated. Compose project names scope volumes; keep the same
project name when returning to your development data. Initial database/user/password
settings apply only when the volume is first initialised. Editing them later does
not update existing PostgreSQL accounts; manage existing accounts explicitly.
The configured local development user is the image's bootstrap administrator;
production role separation and deployment are outside this setup.

From the repository root:

```bash
docker compose stop postgres
docker compose up -d --wait postgres
# Or remove the containers/network while keeping the named volume:
docker compose down
docker compose up -d --wait postgres
```

Do not use `docker compose down -v` or delete the volume to troubleshoot; those
actions remove stored data. No database is reset automatically by the application.
The host-based alternative can use an existing designated development PostgreSQL
instance by setting root `.env` appropriately; Docker is not required for `/health`.

### Apply migrations

Run from `backend/` after `uv sync --locked` and configuring root `.env`.
Virtual-environment activation is not required; `uv run` uses `backend/.venv`.

```bash
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic history
```

`0001_baseline` establishes migration history without application DDL.
`0002_identity` adds users, roles, user-role links, sessions, login-rate counters,
minimal vacancies, vacancy assignments and candidate-owned applications. Only role
names are seeded; no users, passwords, sessions or sample applications are created.
Those first two migrations do not add document storage, screening, DISC or pgvector tables;
later forward migrations add the implemented features, including `0017_document_rag` and
`0018_vacancy_context`. Migrations
are explicit commands; application startup does not apply them automatically.

`app.db.base.Base` supplies shared metadata. Future SQLAlchemy models belong in
`app/models/` and must be imported from its `__init__.py` so Alembic discovers
them. After adding models in later steps, generate and review a migration before
applying it:

```bash
uv run --locked alembic revision --autogenerate -m "describe schema change"
```

`app.db.session.get_engine()` initialises a pooled engine only on database use.
`session_scope()` supports workers/scripts and `get_db_session()` is available as
a future FastAPI dependency. Use synchronous database work in synchronous routes
or a worker, rather than blocking an async route's event loop. Callers explicitly
commit successful writes; failures roll back and sessions always close. App
shutdown disposes any initialised pool. No tables are created on app startup.

`GET /health` remains a liveness endpoint and does not access PostgreSQL. It works
when `DATABASE_URL` is unset or the database server is unavailable; database
operations and migrations require a configured, reachable database.

### Database validation

```bash
uv run --locked pytest -q
```

Without a test URL, the suite checks health independence, configuration, secrets,
session lifecycle and authentication/permission behaviour using in-memory SQLite.
PostgreSQL migration, concurrency and duplicated authentication integration checks
are explicitly skipped. SQLite results do not prove PostgreSQL behaviour.

For a real integration check, create a **new empty test database**, separate from
`wehire_dev`. From the repository root, choose an unused name (shown here as
`wehire_test_001`):

```bash
docker compose exec -T postgres sh -c 'createdb --username "$POSTGRES_USER" --owner "$POSTGRES_USER" wehire_test_001'
```

If that name already exists, choose a new name; never reset or reuse a database
that contains data. From `backend/`, use this wrapper to derive a private test URL
from the configured development URL without printing credentials. Change the
database name in both commands together:

```bash
uv run --locked python - <<'PY'
import os
import subprocess

from app.db.session import get_database_url

env = os.environ.copy()
env["TEST_DATABASE_URL"] = get_database_url().set(
    database="wehire_test_001"
).render_as_string(hide_password=False)
subprocess.run(
    ["uv", "run", "--locked", "pytest", "-q"],
    env=env,
    check=True,
)
PY
```

Alternatively, provide `TEST_DATABASE_URL` privately in the process environment
and run `uv run --locked pytest -q`. The test reads this
variable from the environment, not a test URL stored in `.env`.

The PostgreSQL fixture requires an empty default schema, applies the baseline,
then upgrades to the current head twice and checks that Alembic detects no model
drift. Authentication/permission tests run against both SQLite and real PostgreSQL;
PostgreSQL also verifies atomic throttling across concurrent connections. Test
records are isolated with transactions where possible; migration history and
concurrency-test counters remain in the dedicated database. No database is reset
or dropped. Use a NEW empty test database for another run, and do not migrate it
first: the test fixture applies migrations itself.

To check development data persistence, apply migrations to `wehire_dev`, run
`docker compose restart postgres` from the root, wait for healthy status with
`docker compose up -d --wait postgres`, then run `uv run --locked alembic current`
again from `backend/`. The migration revision should remain unchanged. The same
check after `docker compose down` followed by `up -d --wait postgres` verifies
container recreation with the retained named volume.

## Custom authentication and permissions (Step 3)

Authentication is managed by WeHire; no Auth0, Entra ID or other identity provider
is required. This implementation assumes one company. Multi-company tenancy,
project permissions and additional recruitment actions remain future work.

### Set up and administer through the frontend

The administration UI replaces `cli.py`; no account-provisioning CLI is required.
Existing HR and hiring-manager accounts are NOT automatically administrators.

1. Keep the shared root `.env`; use `AUTH_COOKIE_SECURE=false` only for local HTTP.
2. Start PostgreSQL. From `backend/`, run `uv sync --locked` and
   `uv run --locked alembic upgrade head`. The forward `0003_admin_console`
   migration adds explicit administrator memberships and one-time setup state;
   it never resets records or elevates existing staff. Migrations are not run
   automatically on startup.
3. Set a private `BOOTSTRAP_TOKEN` in root `.env` with at least 32 random
   characters. To generate one without printing it or overwriting an existing key,
   run the following from `backend/`:

```bash
uv run --locked python - <<'PY'
import secrets
from pathlib import Path
from dotenv import dotenv_values, set_key

path = Path.cwd().parent / ".env"
if not path.is_file():
    raise SystemExit("Create the root .env from .env.example first.")
if not dotenv_values(path).get("BOOTSTRAP_TOKEN"):
    set_key(path, "BOOTSTRAP_TOKEN", secrets.token_urlsafe(32), quote_mode="always")
print("Private setup key configured; open root .env locally to retrieve it.")
PY
```

4. Restart the backend after changing settings, start the frontend and open
   `http://localhost:3012/setup`. Enter the private setup key, a new administrator
   email and a password of 6–128 characters. This explicitly creates the first
   HR administrator; it does not overwrite or promote existing accounts.
5. Sign in at `/sign-in`; administrators open `/admin`. Remove `BOOTSTRAP_TOKEN`
   from local/deployment configuration after setup and restart the backend.
   Setup is also permanently closed by database state and administrator history,
   including archived memberships, so deleting accounts cannot reopen it.

**Seed instead of `/setup` (staging and production).** Leave `BOOTSTRAP_TOKEN` empty, set the first
administrator's email and password at the top of `backend/scripts/seed_admin.py`, and run after migrations:

```bash
uv run --locked alembic upgrade head
uv run --locked python -m scripts.seed_admin
```

It applies the same rules as `/setup` (shared code in `app/services/setup.py`): one HR administrator,
never promoting an existing account. It is safe to run on every deploy: once any administrator has existed
it prints "nothing to seed" and exits 0. It exits 1 with a reason if the email or password is invalid.
The password is committed with the file, so change it after first sign-in (Settings → Security).

The setup key is server-side only: never use a `NEXT_PUBLIC_` prefix, place it in a
URL, commit it, or share a populated Postman export. The setup endpoint requires
an exact trusted Origin, is rate-limited, and uses a locked singleton row to
serialize concurrent first-administrator requests. With no configured key,
setup is disabled. There is no public staff registration endpoint; candidate-only
registration is described below.

The protected administration console provides:

| Screen | Available actions |
| --- | --- |
| Team & accounts | Create accounts, grant/revoke roles, enable/disable users, set passwords, explicitly grant/remove administrator access and archive accounts. |
| Vacancies | Create title-only drafts with automatic creator assignment; assigned staff use the recruitment studio for full JD/scorecard setup. Admin title changes follow versioning; they do not overwrite approved snapshots. |
| Staff assignments | Search staff/vacancies, assign staff and remove assigned access. |
| Applications | Review existing candidate-submitted application records and archive an application; manual linking is removed. Resume submission/storage is implemented; source-supported extraction is implemented; screening and other candidate forms remain future work. |

Lists support pagination and archived-record inspection; users and vacancies can
be searched. Password changes and account disabling revoke sessions. Candidate
and staff accounts remain separate, including historical roles. The last active
administrator cannot be disabled, deleted or demoted, and an administrator must
retain at least one staff role. No administrator is seeded by default.

Administrator permission controls global account/access metadata through `/admin`
only. Normal screening/access APIs still require vacancy assignment, even for
administrators. Non-administrator HR/managers cannot manage accounts or grant
themselves access. Every administrative mutation requires a current administrator
session, trusted Origin and CSRF token. The UI displays confirmation for archive,
status and administrator-access changes.

### Candidate self-registration and staff provisioning

- Candidates use `http://localhost:3012/sign-up`, linked from `/sign-in`.
  The form accepts email, password and a client-side password confirmation.
  The backend receives only email/password and assigns `candidate` itself.
  It rejects all additional fields, including roles, administrator flags,
  permissions, user IDs, application IDs and vacancy ownership fields.
- `POST /auth/register` requires an exact trusted Origin. Email is normalised and
  passwords follow the existing 6–128 character creation policy and selected
  password hasher. New users, their candidate role link and no other privileges
  are created atomically. There is no automatic application creation or matching
  of historical applications based on an email address.
- New, existing, disabled and archived emails receive the same `202` acknowledgement.
  Existing passwords, activity/deletion state, roles and sessions are never changed
  by registration. Archived emails remain reserved. Concurrent duplicate requests
  cannot create multiple accounts. The endpoint returns no user ID, password/hash
  or session token and does not set a login cookie.
- Candidates sign in separately using `/sign-in` and then open `/candidate`.
  This page confirms their own authenticated account and links to Resume Submission.
  DISC Result Upload and IQ Test Result Upload are shown as planned cards; mandatory-rule Clarification Response is implemented within Resume Submission (no separate dashboard card).
  Candidates browse approved vacancies and self-apply to create or reuse their own application. Resume uploads use that ownership record. No application-status tracking or automatic AI processing is introduced by submission. Administrators retain application review and archival, not manual linking.
- Staff accounts are created in **Admin → Team & accounts → Create account**.
  Choose HR or hiring manager; assign vacancies in **Staff assignments**. Role
  grants/revocations and administrator membership remain protected administrator
  actions. There is no staff self-registration page/API or client-selectable
  privileged role in candidate registration. Administrators can still provision
  candidate accounts if needed.
- Registration throttles are independent from login/setup counters, persist in
  PostgreSQL across workers and return `429` with `Retry-After`. Defaults are
  `AUTH_REGISTER_EMAIL_LIMIT=3` per normalised email and
  `AUTH_REGISTER_IP_LIMIT=10` per client IP in
  `AUTH_REGISTER_WINDOW_SECONDS=3600`. The IP dependency also counts field-invalid
  JSON registration requests. A trusted-Origin rejection occurs before DB work.
- **Email verification is planned, not implemented.** Registration validates email
  syntax but sends no verification email and does not verify mailbox ownership.
  New candidate accounts can sign in immediately. The UI uses a generic receipt,
  never a claim that verification was sent or completed.

No new schema migration is required for registration: it uses the existing users,
roles and namespaced rate-limit counter records. Existing databases still need
the current migration head (`0003_admin_console`). Optional registration settings
are documented in the shared root `.env.example`; code defaults apply when they
are absent. Restart the backend after changing configuration.

### Numeric IDs, timestamp order and soft deletion

Every application table has an integer `id` primary key generated by PostgreSQL
`IDENTITY` starting at 1. Foreign keys are integers too, including `role_id` on
`user_roles`. Roles retain their stable names (`hr`, `hiring_manager`, `candidate`)
for permission checks. API responses return numeric IDs; routes and administration forms
accept positive integer IDs. Session cookie tokens remain cryptographically random;
an integer session row ID is never a login credential.

IDs increase independently per table; they are identifiers, not gap-free row
numbers. Rollbacks and upserts can consume sequence values. Deleted records keep
their IDs, and IDs are not renumbered or reused to fill gaps.

All business columns appear first. Date/time fields follow them, ending with
`created_at`, `updated_at`, **`deleted_at` as the last column**. Session expiry and
revocation dates, and rate-limit expiry, also sit in the timestamp section. The
schema uses timezone-aware timestamps; ORM updates maintain `updated_at`.
Administration API/UI dates use `YYYY-MM-DD HH:mm:ss`, for example
`2026-11-27 12:09:48`, in Asia/Kuala_Lumpur (UTC+08:00). The display format does
not convert database timestamps to text or discard stored precision.

Normal ORM reads and updates exclude records where `deleted_at` is populated.
The application converts `Session.delete(record)` to soft deletion and rejects
bulk `Session.execute(delete(...))`. Foreign keys use RESTRICT rather than physical
cascading deletes. Old login counters are archived by timestamp, not removed.
Explicit schema downgrades remain destructive migration operations and are not
used for deleting application records.

Use the administration screens' **Archive**, **Roles** and **Remove access**
actions instead of terminal commands. Archiving a user also disables it,
revokes/archives its sessions and soft-deletes its administrator membership,
role links, assignments and owned applications. Archiving a vacancy soft-deletes
its assignments and applications. Revoking a role or assignment removes access
immediately. **Disable** only disables an account and revokes sessions; it does
not mark the account deleted.

Re-granting a role or re-assigning a vacancy explicitly restores its existing
link row instead of duplicating it. Candidate/staff account separation is enforced
against historical roles too. Emails and application/assignment uniqueness remain
reserved across archived rows. Job/vacancy audit records are implemented; general
restore UI and broader authentication/admin audit coverage remain future work; trusted maintenance code may use
`.execution_options(include_deleted=True)` to inspect retained rows. Normal APIs never accept this option. Only administrator list endpoints expose
a restricted `include_archived` option for authorised inspection.

The uncommitted `0002_identity` migration was revised before it was applied to the
development database (confirmed empty). Fresh databases get this schema directly.
No existing UUID database was reset or converted. A database already on the older
UUID version of this revision needs a separately reviewed data-preserving
conversion migration; do not reset it or blindly reuse this revised revision.

### API and access behaviour

| Endpoint | Requirement / result |
| --- | --- |
| `POST /auth/register` | Public candidate-only registration with trusted Origin, strict fields, independent limits and generic `202` acknowledgement. |
| `POST /auth/login` | JSON email/password plus exact trusted `Origin`; returns identity and sets the session cookie. Generic failure for wrong, missing or disabled accounts. |
| `GET /auth/me` | Valid session; returns user ID, email, database-backed roles and explicit `is_admin` status. |
| `GET /auth/csrf` | Valid session; returns the session-bound CSRF token for state-changing requests. |
| `POST /auth/logout` | Valid session, trusted `Origin` and `X-CSRF-Token`; revokes the session and expires its cookie. |
| `GET /staff/access` | HR/hiring-manager role; returns only assigned vacancy IDs/titles (empty if none assigned). |
| `GET /staff/applications/{id}/access` | Staff role AND vacancy assignment; returns a minimal permission acknowledgement. |
| `GET /applications/{id}/access/{capability}` | Candidate role AND application ownership. Capabilities: `resume-submission`, `disc-result-upload`, `clarification-response`. |
| `GET /health` | Public liveness check; never accesses PostgreSQL. |
| `GET /setup/status`, `POST /setup/admin` | One-time setup availability and secret-key-authorised initial administrator creation. |
| `GET /admin/summary` | Administrator-only metadata counts. |
| `GET/POST /admin/users` | Paginated/searchable accounts and account creation. |
| `PUT /admin/users/{id}/administrator` | Explicit administrator grant/removal; protects the last active administrator. |
| `PATCH /admin/users/{id}/status`, `PUT /admin/users/{id}/password` | Enable/disable accounts or set a password; disabling/password changes revoke sessions. |
| `POST /admin/users/{id}/roles`, `DELETE /admin/users/{id}/roles/{role}` | Explicit role grant/revocation, including safe restoration of an archived role link. |
| `DELETE /admin/users/{id}` | Soft-delete account and related access. |
| `GET/POST /admin/vacancies`, `PATCH/DELETE /admin/vacancies/{id}` | Admin metadata list/create; creation assigns the creator. Title edits and soft deletion require assignment. Title edits create/reuse drafts and preserve approved snapshots. List rows include `vacancy_status` (`draft`/`approved`/`archived`); without `include_archived=true`, both soft-deleted and staff-archived vacancies are hidden (the summary count matches). |
| `GET/POST /admin/assignments`, `DELETE /admin/assignments/{id}` | Staff-vacancy assignment management. |
| `GET /admin/applications`, `DELETE /admin/applications/{id}` | Review retained candidate-submitted ownership records and soft deletion; POST creation has been removed. |

Candidate APIs support approved vacancy discovery, self-application and private resume uploads/previews. No application-status tracking, screening scores or DISC results are returned. Records
outside a user's scope return `404` to avoid confirming their existence. Missing,
invalid, expired, revoked or disabled-account sessions return `401`; role or CSRF
failures return `403`.

### Session and request security

- Passwords use plain unsalted SHA-256 via Python `hashlib`, stored as
  `sha256$<hex-digest>`, as explicitly selected for this project to avoid Argon2's
  memory cost. This is a fast hash and provides weaker offline password protection
  than Argon2id/PBKDF2; it is not an equivalent password-hardening scheme.
  Verification uses constant-time comparison. Password hashes and session tokens
  are never returned in API payloads. Argon2 is no longer a dependency.
- Existing Argon2 hashes cannot be converted without the original password. A
  authorised administrator can use **Team & accounts → Password** to set
  a password in the selected format and revoke existing sessions. No automatic
  account/hash reset is performed.
- Sessions use random 256-bit opaque tokens, stored only as SHA-256 hashes in
  PostgreSQL. The host-only `wehire_session` cookie is HttpOnly, SameSite=Lax,
  path `/`, and Secure according to `AUTH_COOKIE_SECURE`. Default absolute expiry
  is eight hours (`AUTH_SESSION_SECONDS`); logout, account disabling and expiry
  are checked server-side. Signing in rotates a session presented by that browser.
- State-changing requests must match an exact `CORS_ORIGINS` origin. Login uses
  this check against login-CSRF. Authenticated mutations must additionally use
  `require_csrf` and the synchroniser token from `/auth/csrf`. Browser fetches use
  `credentials: "include"`; the token is kept in memory, not localStorage.
- Authentication/access responses are `no-store`. Backend checks derive identity,
  roles, assignments and ownership from the database, never submitted IDs/roles.
- Login limits apply to all attempts, successful or failed: default 5 per account
  and 30 per client IP per fixed 300-second window. PostgreSQL counters are atomic
  and shared across processes; `429` includes `Retry-After`. Counters contain
  hashed keys; old counters are soft-deleted on login and remain stored. This is application throttling,
  not comprehensive network/DDoS protection.
- Local launch commands disable proxy headers so clients cannot forge their IP.
  Behind a deployment proxy, configure only explicitly trusted proxy addresses.
  Keep frontend/API on the same site, use HTTPS and secure cookies in deployment.
  Use `localhost` consistently for browser URLs; do not mix it with `127.0.0.1`.

Self-service password reset/recovery, MFA, email verification and automated
session-retention maintenance are planned. Administrators can set passwords and disable
accounts now; do not claim recovery or production deployment checks are complete.
DISC remains a separate future application record, never part of screening scores.

## Run the frontend on the host (alternative)

In a second terminal, from the repository root:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:3012>. Both `npm run dev` and `npm start` use port 3012.
`NEXT_PUBLIC_API_URL` points to the backend and
defaults in the example to `http://localhost:8012`. Variables prefixed with
`NEXT_PUBLIC_` are public browser configuration, not secrets.
The frontend reads the shared root `.env`; no `frontend/.env.local` is needed.
The frontend opens the protected staff workspace (redirecting unauthenticated users
to `/sign-in`) and calls the authentication/access APIs. Administrators can open
`/admin`; first-time setup is at `/setup`. Candidate sign-up is at `/sign-up`,
and signed-in candidates use `/candidate` to open `/candidate/resume`. Resume submission
is implemented; DISC remains planned; mandatory-rule answer forms and deterministic eligibility are implemented. Authenticated vacancy listing/detail pages are available; no application-status tracking is provided.

Validate a production build:

```bash
npm run build
```

## Branch workflow

Develop and validate changes on `staging`. Open a pull request from `staging`
to `main` when changes are ready for review. Do not push changes directly to
`main`. Keep local environment files and dependency directories out of Git;
commit `.env.example` templates and the npm lockfile.


### Step 9 — Source-supported resume evidence (implemented)

The internal extraction flow is:

`Resume upload → immutable original in BYTEA → assigned staff enqueues extraction → PostgreSQL worker → bounded source parser → optional same-model vision OCR → Evidence Extraction Agent → schema/quotation checks → atomic evidence + job result + audit completion`.

No eligibility checks, matching, ranking or screening scores run in this step. DISC remains separate. Candidates receive no internal evidence or LLM logs.

- **Shared parsing:** `services/document_parser.py` is the single parser used by upload text previews and background processing. `resume_text.py` is a compatibility entrypoint, not a separate extraction implementation. The original upload preview remains an immutable snapshot. Once an extraction succeeds, the existing authorised `/text` API returns the latest processing run's readable source text; original bytes and older runs are retained.
- **Source references:** PDF segments reference actual one-based pages (`pdf/page/2`). DOCX references identify the OOXML part and structural path, for example `word/document.xml/document[1]/body[1]/tbl[1]/tr[1]/tc[1]/p[1]`, or a header/footer paragraph. DOCX page numbers are never fabricated. Segment identifiers (`s000001`, etc.) come from the backend, not the LLM.
- **Evidence contract:** skills, employment, projects and education contain nullable fields and citations. Descriptions may faithfully summarise or paraphrase the cited evidence; fields are no longer required to occur verbatim in quotations. A citation must reference a real backend segment and contain a matching source quotation (with Unicode/whitespace normalization). Server checks still reject malformed schema output, invalid references, fabricated quotations, blank/empty facts and duplicate facts. Missing categories remain empty and missing facts null. Citation checks do not establish semantic accuracy: a genuine quotation can still accompany an unsupported or misleading summary. HR must review evidence, especially OCR-derived sources. The planned quality/auditor review is an additional layer and is not implemented by this extraction step.
- **Prompt contract:** each task uses its single current system prompt and Pydantic schema. There are no prompt/schema revision constants, selectors or new tracking fields. The backend accepts only the two obsolete labels when reading historical stored task/result JSON and omits them from current APIs; unrelated unexpected fields are still rejected. Schema-structure changes still require compatible readers or migrations. Parser metadata, document history and approved configuration versions remain intact.
- **Prompts:** `app/prompts/evidence_extraction.py` owns the active extraction instructions; `app/prompts/resume_ocr.py` owns transcription instructions. Resume text and images are untrusted data in user messages. They cannot change system instructions or select tools.
- **Jobs and safety:** `resume.extract` is allowlisted. Jobs snapshot document/version, pinned approved configuration, parser/prompt/schema versions, model/endpoint and limits; no credentials or original bytes are copied into the queue. Scoped idempotency keys reuse accepted requests and reject conflicts. Repeated execution may repeat a provider call, but a unique extraction per job plus the existing fenced job/result transaction prevents duplicate saved evidence. Upload replacement marks older evidence superseded, including replacement during processing. New work targets only the latest resume version.
- **Accounting:** extraction and transcription all use `llm_calls`, with actual `input_tokens`, `output_tokens`, `total_tokens`. Missing usage stays null. Call outcomes survive failed validation and stale leases. Calls are linked through their job to the document/version snapshot. The existing scorecard adapter interface and behaviour are retained through compatibility imports; shared HTTP/accounting code lives in `agents/model_client.py`. No raw prompts or responses are logged.
- **Storage:** `evidence_extractions` retains each completed run and provenance, `evidence_sources` retains parser/OCR segments, and `candidate_evidence` retains fields and citations referencing source IDs. All use integer IDs and trailing timestamp columns; PostgreSQL append-only guards preserve processing history. Deleting an account/application revokes access without deleting its original or evidence history. No resume checksum or payload hashes are introduced; queue-level idempotency/lease hashes remain operational infrastructure.

**Internal APIs** (assigned HR/hiring manager only):

| Method | Path suffix under `/staff/applications/{application_id}/resumes/{document_id}` | Purpose |
| --- | --- | --- |
| POST | `/extraction-jobs` | Queue extraction; requires CSRF and an `Idempotency-Key`; no request body |
| GET | `/extraction-jobs` | List extraction job history |
| GET | `/extraction-jobs/{job_id}` | Status, safe failure reason, call/token summaries and result |
| GET | `/evidence` | Source segments, structured evidence and superseded flags |

Use the existing candidate/staff resume `/text` and `/download` endpoints for the readable preview and original attachment. Evidence APIs do not create candidate tracking/browsing features.

**Configuration and migration**

```bash
# Explicit migration; never performed during image build or application startup.
docker compose build backend
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d backend worker
```

The forward migration is `0009_resume_evidence`; it does not modify existing originals or previews. The worker now receives the same parsing limits as the backend. The shared root `.env`/`.env.example` adds:

```dotenv
RESUME_VISION_ENABLED=true
RESUME_OCR_MAX_PAGES=5
```

`RESUME_VISION_ENABLED=false` disables image calls and produces an explicit `ocr_unavailable` failure when a scan needs OCR. `RESUME_OCR_MAX_PAGES` bounds image calls per job (1–20; default 5); the existing worker deadline also bounds total processing, so large scans may time out and require a smaller document or a reviewed runtime adjustment. `RESUME_TEXT_MAX_CHARS`, file/page/expanded-archive limits and subprocess timeouts apply to both parser paths. Text beyond the limit is not silently screened: extraction fails while the bounded preview and original remain available.

**Scanned PDFs and limitations**

The approved `pypdfium2` + Pillow renderer converts one bounded page at a time to PNG in a secret-free subprocess. Empty-text PDF pages use the existing Alibaba model for transcription, with single-attempt validation and individual call accounting; sources carry `method=vision_ocr`. Blank/unreadable pages, unsupported models, page limits and provider failures never become successful empty evidence. Mixed documents require every empty-text page to be readable; blank decorative pages therefore need removal. DOCX embedded images and textless DOCX files currently require a text-based replacement document; DOCX image OCR is not implemented. PDFs with an incomplete existing text layer may need a corrected text-based copy; this is not a layout-quality classifier.

Alibaba documents text/image input for `deepseek-v4.1-flash` and a Singapore multimodal endpoint ([official reference](https://www.alibabacloud.com/help/en/model-studio/deepseek-api)). Workspace/model permissions must be verified for the configured deployment; the application preserves the existing Singapore base URL and fails safely on unavailable image requests. OCR is an AI transcription, not independently verified ground truth. It may be inaccurate. No malware scanning capability is added; uploads retain the existing `validated_unscanned` status and validation protections.

**Verification boundary (Step 9):** The automated suite uses mocked provider responses. A separate live check used one synthetic scanned resume against the configured Alibaba Singapore deployment and completed both transcription and evidence extraction with reported usage for both calls. It did not send real candidate data. This proves the tested deployment path, not general OCR accuracy or support for every document.

**Completed checks:** full backend suite on a new PostgreSQL database (401 passed, 1 expected skip); final focused PostgreSQL regressions after the last changes (141 passed); isolated Linux/Docker parser, upload and evidence checks (81 passed); frontend lint/build; candidate upload/download/preview/version-history and mobile browser checks; Postman evidence requests for queued and completed jobs; and the separate two-call live synthetic OCR/extraction check. Test containers were stopped with volumes retained. Development migrations/data were not modified.


### Candidate vacancy browsing and self-application (implemented)

Candidates now use **Explore vacancies → View role → Apply / Upload resume**. Only authenticated candidates can browse active approved vacancies. The server projects the latest approved title, JD, responsibilities, seniority, location and employment type; draft edits, scorecards, weights, internal notes and other applicants are never included.

| API | Behaviour |
| --- | --- |
| `GET /candidate/vacancies?q=&limit=12&offset=0` | Candidate-only title/location search and pagination; approved vacancies only. |
| `GET /candidate/vacancies/{vacancy_id}` | Candidate-safe approved role details. |
| `POST /candidate/vacancies/{vacancy_id}/apply` | CSRF-protected self-application, optional empty `{}` body; rejects owner/role/permission fields. Returns 201 on creation or 200 when reusing the same application and an owned resume URL. |

The existing `applications` unique constraint on `(candidate_user_id, vacancy_id)` and vacancy row locking prevent duplicate applications, including concurrent requests. Archived application pairs remain reserved: self-application returns 409 without restoring the row. Unavailable, draft-only, deleted or archived vacancies return 404. Approval/availability is rechecked on application and upload; existing authorised downloads/history remain available. Staff permissions still require their vacancy assignments.

`POST /admin/applications` and the admin creation/linking dialog were removed. Application listing and archival, existing applications/documents/evidence, and staff-to-vacancy assignment controls remain. No schema migration, dependency or environment-variable change is required for this feature; apply any already-pending migrations explicitly as usual.

Implementation: `schemas/candidate_vacancy.py`, `crud/candidate_vacancies.py`, `services/candidate_vacancies.py`, `api/routes/candidate_vacancies.py`; Next.js candidate vacancy listing/detail pages and components; contextual resume navigation; admin UI removal; audit events `application.self_applied` / `application.reused`. No application-status tracking, JobStreet integration, scheduling, invitations or new AI behaviour is added. DISC remains separate from screening scores.

**Self-application validation:** 425 backend tests passed with 1 expected skip against a new PostgreSQL test database, including concurrent applications, approval/draft visibility, source-file compatibility and archival races. Frontend lint/build and real desktop/mobile browser checks passed for vacancy listing/detail/search, selecting a second vacancy, uploading/downloading/previewing its resume, reapplying without duplicates, retained history, admin review and preserved staff-assignment controls. The Candidate Vacancies Postman folder passed 5 requests / 6 assertions. No development database reset or volume removal was performed.


## LangChain model calls

Scorecard drafting, resume evidence extraction and scanned-page transcription now share a
`langchain-core` chat-model integration in `app/agents/model_client.py`. LangGraph and an
unrestricted agent/tool loop are not installed. Each task still runs in the existing PostgreSQL
worker and performs its own Pydantic and domain validation after model output is returned.

The shared `AlibabaChatModel` implements LangChain's `BaseChatModel` interface and uses literal
`ChatPromptTemplate` messages. It invokes one bounded HTTP request per call through the existing
Alibaba-compatible transport. Keeping this transport preserves the 500,000-byte response cap,
worker deadline checks, timeout/error classification, endpoint restrictions, no redirects/proxy
inheritance, and response accounting before lease cancellation. There are no implicit model/SDK
retries or model-result caching. Worker retries remain explicit and separately recorded
in `llm_calls`; provider-reported usage stays authoritative and absent usage remains NULL.

Root `.env` settings `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL`
remain server-side. The Singapore compatible-mode endpoint and configured model are passed through
unchanged, including OCR image content and `response_format=json_object`. JSON object mode is not
a substitute for validating the Pydantic schema and screening rules. Mocked request-contract tests
verify this integration; they do not prove current model availability or image support on a live
Alibaba deployment. No paid verification call is required or made by the test suite.

Prompts stay under `app/prompts/`, with one active system prompt per task.
Every execution uses the latest code and Pydantic schema directly. Prompt/schema revision tracking
and selection have been removed from active prompts, job creation, results, call logs and APIs.
Stored historical JSON can still be read through narrow compatibility handling; it is not rewritten.

Each LLM task has a fixed `SYSTEM_PROMPT` (or `system_prompt()`), a readable `PROMPT` user-message
placeholder template under `app/prompts/`. The task-specific values
are filled at runtime from the immutable job snapshot and authorised source data:

| Prompt file | Dynamic input placeholders |
| --- | --- |
| `scorecard_drafting.py` | `{brief}`, `{revision_request}`, `{previous_proposal}`, `{output_schema}`, `{synthetic_example}` |
| `evidence_extraction.py` | `{document_id}`, `{document_version}`, `{segments}`, `{output_schema}`, `{synthetic_example}` |
| `resume_ocr.py` | `{page}`, `{output_schema}`, `{synthetic_example}`; image stays a separate multimodal block |
| `clarification.py` | `{configuration_id}`, `{mandatory_rules}`, `{role_context}`, `{revision_request}`, `{previous_draft}`, `{output_schema}`, `{synthetic_example}` |

`app/prompts/rendering.py` uses the installed LangChain `PromptTemplate` with code-owned f-string
syntax. `render_prompt(PROMPT, **values)` checks that variable names match exactly, JSON-encodes
each value, then formats once. Missing/extra variables fail with a value-free error. Braces,
JSON, XML-looking text and template-looking strings inside inserted data remain literal; values
are never rendered again as templates. `.format()` does not invoke an LLM or start tracing.
Rendered strings are supplied as literal user messages to the existing shared model adapter;
untrusted task inputs are never interpolated into the authoritative system instructions.
Task messages use this renderer; OCR images remain separate image blocks. Invalid output fails without requesting a corrected response.
No API, database, job snapshot/output schema, environment setting or prompt-version tracking changes
are required. Matching remains a later step; the deterministic Eligibility Agent has no LLM prompt.

System instructions retain readable plain-text sections for role, instructions, constraints and the output
contract. The optional XML formatting helper has been removed; structured output is still defined
by the supplied Pydantic JSON schema. Role briefs, revision requests, resumes, images and previous
answers remain separate untrusted data messages. Synthetic examples illustrate format only.
Descriptions may paraphrase faithfully, but source quotations must match. Citation checks cannot
establish semantic accuracy; the future quality/auditor agent remains a separate planned layer.

The LangSmith SDK is installed for LangChain compatibility and its `tracing_context(enabled=False)` control.
This context explicitly suppresses external tracing around model calls, even when the host enables
LangSmith tracing variables. No external tracing configuration is needed; do not add recruitment
payloads to external callback handlers. Model parameters exclude the credential-bearing transport,
worker state and source data. Existing safe accounting/audit logging remains the observability path.

After pulling these dependency changes, rebuild both Python services; restarting an old image is
insufficient:

```bash
docker compose stop backend worker
docker compose build backend worker
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d --no-deps backend worker
```

For host execution, run `cd backend`, `uv sync --locked` and `uv run --locked alembic upgrade head`. Use a new
idempotency key to request another run; failed/completed jobs do not rerun automatically. Do not delete prior jobs or results.

Relevant checks (provider responses are mocked; database checks need a **new empty test database**):

```bash
uv run --locked pytest tests/test_langchain_model.py tests/test_evidence.py tests/test_evidence_postgresql.py tests/test_llm_calls.py tests/test_llm_calls_postgresql.py tests/test_scorecards.py tests/test_scorecards_postgresql.py -q
```


Shared LangChain parameters for newly enqueued scorecard/evidence jobs (including OCR):

| Parameter | Root environment setting | Behaviour |
| --- | --- | --- |
| Model | `LLM_MODEL` | Copied into the immutable job snapshot |
| API key | `LLM_API_KEY` | Server-only `SecretStr`; excluded from LangChain model serialization, snapshots and logs |
| Endpoint | `LLM_BASE_URL` | Snapshot-backed, validated HTTPS OpenAI-compatible endpoint |
| Provider options | `LLM_EXTRA_BODY` | Optional JSON object merged into requests; cannot override core fields |
| Temperature | `LLM_TEMPERATURE=0.1` | Finite value from 0 inclusive to 2 exclusive; passed in the provider request |
| Output limit | `LLM_MAX_TOKENS=8000` | Positive integer, application cap 32768; also respect the selected model's actual limit |
| Request timeout | `SCORECARD_TIMEOUT_SECONDS=45` | Existing shared setting, capped by the worker's remaining deadline |

These are real fields on the shared LangChain model and drive the bounded HTTP request.
No stop sequences or automatic retries are enabled; `max_retries=0` remains fixed.
Temperature/max tokens are frozen at enqueue, so changing `.env` does not alter an existing job.
Older snapshots lacking these new fields retain the previous behaviour: temperature omitted and
8000 output tokens. Secrets remain runtime-only, so keys can rotate without rewriting jobs.
Model-parameter changes alone need no migration; apply the metadata-removal migration described below. Recreate the backend/worker containers to load changed Compose env
settings (a restart alone does not reload `.env`), and use a new idempotency key for a new job.
Lower temperature does not guarantee correctness, and supported token limits depend on the model.


With the single-active-prompt policy, a retry after deployment may use changed instructions or
validation. Historical prompt behaviour is not reproduced. Stop/drain workers before deploying;
use the same backend code for all services, and account for stored JSON when changing schema shape.

### Removing obsolete AI metadata columns

Forward migration `0010_remove_ai_versions` removes the obsolete diagnostic columns from
`llm_calls` and `evidence_extractions`. It replaces the LLM trigger function to retain all other
source, terminal-state and token-usage protections. No existing migration file is rewritten.
Existing job payloads/results remain stored as-is; only known retired keys are discarded on reads.
No authentication, parser metadata, document/configuration versions or source revisions are removed.

Apply explicitly with backend and worker stopped before running code that expects the new schema:

```bash
docker compose stop backend worker
docker compose build backend worker
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d backend worker
```

PostgreSQL must be running for migration. Host alternative, from `backend/`:
`uv run --locked alembic upgrade head`. This migration removes obsolete column values; it does
not delete call/evidence rows, files, token counts or JSON history. Downgrade is intentionally blocked
because the discarded labels cannot be reconstructed. No live paid LLM calls are needed for tests.


### Staff resume review interface

Assigned HR/hiring managers can open **Workspace → Resumes** at `/staff/resumes` (also linked
from the vacancy studio). Select an assigned vacancy, then a candidate application and resume
version. Download the protected original, click **Extract evidence**, and view queued/running/
succeeded/failed states and explicit retry controls. Active requests are polled automatically;
refreshing the page reloads persisted job history. A failed network submission retains its
idempotency key for retry; a confirmed new extraction uses a fresh key. No AI job is started by
opening a page, selecting a candidate, refreshing or downloading a file.

Saved results show skills, employment, projects and education with supporting quotations and
expandable source context, including OCR labels where applicable. Earlier resume versions and
successful extraction results remain readable; only the latest resume for an active approved
vacancy can be submitted for new extraction. An earlier successful result is labelled clearly
when a newer attempt failed. Evidence remains internal. Separate eligibility and matching controls are now available on
this staff page; ranking, quality-review agents and DISC interpretation remain planned.

The new read endpoint `GET /staff/vacancies/{vacancy_id}/applications?limit=20&offset=0` provides
paginated application IDs, candidate account emails and application dates for assigned staff only.
It rechecks database-backed assignment and excludes archived records. Existing download,
extraction enqueue/history/status and evidence APIs remain authoritative for access checks and
CSRF protection. Postman **Resumes → Staff Applications** documents the listing endpoint.
No new tables, migrations, dependencies or automatic extraction triggers are introduced.

Validation for this interface: full backend suite on a new test PostgreSQL database: 503 passed, 1 skipped; frontend lint and production build passed. Chrome checks used an isolated synthetic backend for extraction/status/evidence, quotations, downloads, history, failed-job retries, uncertain-request idempotency, assignment/role/session states, revoked access and mobile/tablet layouts. No paid AI calls or development-data changes were made. These browser mocks do not replace live-provider acceptance testing.

## Step 10 part 1 — staff mandatory-question questionnaires

**Implemented:** staff generation, revision, saved drafts, assigned HR/hiring-manager publication, stale-source checks,
worker recovery/idempotency and per-call token accounting. Part 2 now adds candidate answers
and deterministic eligibility review. **Not implemented:** post-screening follow-up conversations or LangGraph.
The existing scorecard `clarify_then_manual_review` compatibility value does not enable an automated
follow-up workflow; missing resume evidence remains unresolved for manual review.

Apply the forward migration explicitly (not on application startup):

```bash
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d --build backend worker frontend
```

Local alternative, from `backend/`: `uv run --locked alembic upgrade head`, then start the backend,
frontend and existing worker as documented above. Migration `0011_mandatory_questionnaires`
adds the questionnaire tables and immutable history guards. Forward migration `0012_question_conditions`
allows multiple questions per rule, adds condition positions and all/any policies, and preserves
existing IDs, question text, flags and publication history. Timestamps retain their exact values
and stay in the final columns. Earlier single-question records become
all-of-one groups; existing review flags remain flags, not automatically split questions. No new environment
variables or dependencies are required; existing server-side Alibaba/model settings are reused.

Open **Vacancies → an approved version → Mandatory questions**. Generate, wait for completion,
select a saved draft, inspect every condition question, All / Any policy and flag, request revisions if needed, then use the assigned
HR or hiring manager account's review checkbox and **Approve and publish**. Revised drafts are separate history entries;
select the new entry after it completes. No candidate communication occurs in this task.

All endpoints use `/staff/vacancies/{vacancy_id}/versions/{configuration_id}`:

| Method and suffix | Purpose |
| --- | --- |
| `GET /questionnaires` | Scoped rules, draft/publication history, permitted actions and job summaries. |
| `POST /questionnaire-jobs` | Generate with `{}` or revise with `parent_questionnaire_id` and `instruction`; returns 202. |
| `GET /questionnaire-jobs/{job_id}` | Status, safe errors, audit history and provider-reported token usage. |
| `POST /questionnaires/{questionnaire_id}/publish` | Assigned HR or hiring manager; Requires `{"review_confirmed":true}`. |

Mutations require the existing session, trusted Origin and X-CSRF-Token. Generation also requires a
stable Idempotency-Key: reuse it for a retry of the same request, use a fresh key for a new action.
No client-supplied rules/roles/ownership are accepted. Review flags are retained as flags, not silently
converted to questions or met outcomes. Publications cannot be replaced; same-publication retries are
idempotent. Configurations without mandatory rules need no questionnaire. Older/inactive configurations
remain readable but cannot start generation or publish a draft.

Provider outages use the worker's bounded retries; invalid output fails on its first response.
Short transactions save the draft, items, job result and completion audit together under the current
lease. Token records are independently retained, including failed calls. Human semantic review is
required; a valid question schema alone does not establish suitability or truth.

### Multiple questions for one mandatory rule

A question is an atomic condition, not an entire rule. One rule can therefore have multiple question
rows with the same `rule_id`, different integer question `id` values and per-rule `position` values
starting at 1. All questions for one rule share `combination`: `all` (AND) or `any` (OR), as proposed
by the agent and approved by HR. Up to five distinct conditions per rule and 250 questions per
questionnaire are allowed. Question IDs/positions are assigned by the backend, never invented by the LLM.
A review flag is exclusive with questions for that rule, has position 0 and no combination policy.
Mixed policies, duplicate wording, unknown IDs, missing rule coverage and question/flag overlap
are rejected. Multiple-question model output must specify its policy explicitly.

Example: “Accept full-time work AND work onsite in Maluri, Cheras” becomes two questions sharing
the same approved `rule_id` and `combination=all`. Explicit certification A OR certification B
becomes two questions with `combination=any`. Mixed/nested logic requires a review flag; the agent
must not guess or discard conditions. Staff review shows rule count separately from question count.

Existing queued snapshots and historical single-question JSON results remain readable using an
all-of-one default. Existing published questionnaires stay immutable; they are not regenerated.
After publication, a new approved configuration is still required for a different questionnaire.
The deterministic Eligibility Agent aggregates all/any conditions as described in Step 10.
Candidate answers and staff review are implemented in part 2 below.

## Step 10 part 2 — candidate answers and deterministic eligibility

**Implemented:** application-bound published questions within `/candidate/resume`, Yes / No /
Need to discuss answers, explicit clearing, immutable full answer snapshots, optimistic concurrency,
idempotent retries and assigned-staff review in `/staff/resumes`. No LLM/provider call is used.
The Clarification Agent and published questionnaire models are reused unchanged. Resume upload
is independent of answering; candidate responses are not inferred from resumes.

### Fixed application context and history

Forward migration `0013_candidate_eligibility` adds `application_screening_contexts`,
`eligibility_submissions` and `candidate_mandatory_answers`, plus scoped foreign keys and
append-only guards. Existing applications with resumes bind to their earliest original's approved
configuration; original files, metadata and questionnaire records are untouched. Older no-resume
applications remain unbound until explicit candidate confirmation or the first resume submission.
New self-applications bind to the approved configuration selected at application time.

A newer approval never rebinds an existing application, copies answers or changes published
questions. Later resume uploads use the pinned configuration. Staff sees a newer-requirements
warning. Legacy mixed-configuration resume histories are preserved; a latest-resume mismatch
keeps eligibility unresolved for manual review, and is not silently repaired. Existing bindings
have no edit/rebind endpoint. Deleted applications lose access while history remains retained.

Answer submissions are full snapshots, not patches: omitted question IDs become unanswered.
Each update includes the latest `previous_submission_id`, creating the next sequence while retaining
every earlier response and evaluation. Stale concurrent updates return 409. Same-key/same-payload
retries replay without duplicating answers or audits; a changed payload with the same key returns 409.
Saving answers, the deterministic evaluation snapshot and audit references is one transaction.
Candidate history exposes their answers only; internal eligibility snapshots are staff-only.

### Deterministic rule outcomes

| Policy | Met | Not met | Unknown |
| --- | --- | --- | --- |
| All (AND) | Every condition is Yes | Any condition is No | Otherwise, including unanswered / Need to discuss |
| Any (OR) | Any condition is Yes | Every condition is No | Otherwise, including unanswered / Need to discuss |

Unpublished, flagged, missing, inconsistent or unavailable requirements remain unresolved.
No mandatory rules produces `no_mandatory_checks`, not a hiring recommendation. Staff sees
questions, saved answers, per-rule reasons, counts and historical snapshots, clearly labelled
**candidate-reported confirmations, not independently verified facts**. A NOT MET result never
automatically rejects an application. Unclear resume evidence always goes to manual HR review.
No semantic contradiction detection, weighted scoring/ranking, follow-up generation, automatic
screening reruns, Matching, Quality Validation, LangGraph or DISC processing is added.

### APIs and setup

| Method and endpoint | Access / purpose |
| --- | --- |
| `GET /applications/{id}/mandatory-questions` | Owning candidate; safe published questions, current answers and binding availability. |
| `POST /applications/{id}/mandatory-context` | Owning candidate; explicit first confirmation with configuration ID and `confirmed:true`; existing bindings cannot switch. |
| `POST /applications/{id}/mandatory-answers` | Owning candidate; exact configuration/questionnaire, previous snapshot ID and answer list. |
| `GET /applications/{id}/mandatory-answers/history` | Owning candidate; latest 50 retained answer snapshots. |
| `GET /staff/applications/{id}/eligibility` | Assigned staff; current deterministic checks and latest 50 historical snapshots. |

Candidate mutations require the existing session, trusted Origin and CSRF. Answer saves also
require Idempotency-Key; Postman's Mandatory Answers folder manages it automatically. Ownership,
publication, configuration, question scope and answer enums are enforced server-side. IDs, roles
and ownership cannot be supplied by the client. All stored history remains in PostgreSQL; no
new environment variables or dependencies are required.

Apply explicitly, from the repository root:

```bash
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d --build backend frontend worker
```

Local alternative from `backend/`: `uv run --locked alembic upgrade head`, then start the existing
backend/frontend commands. The worker is unchanged; answer evaluation runs synchronously without
background AI jobs. To test: apply to an approved vacancy, publish its questionnaire as assigned HR or hiring manager, select
that application in Resume Submission, save/clear/update answers, then open the same application
in Staff Resumes and inspect Mandatory requirement confirmations. No paid provider calls are
needed to test answers against an already-published questionnaire.

Step 11 validation uses mocked providers and fresh isolated PostgreSQL databases. It covers exact
criterion coverage, fabricated references/quotes, unknowns, per-criterion Decimal rounding,
partial/final totals, assignment/CSRF boundaries, pinned requirements, retries, abandoned leases,
concurrent enqueue, superseded inputs and atomic results/audit. Synthetic Chrome checks cover
staff controls, retained retry keys, partial/final display, anchors, quotations, result history
and mobile layout. These checks do not establish live-model semantic accuracy.

## Step 13 — event-driven LangGraph recruitment (implemented)

Two independent StateGraphs share the event coordinator in `services/recruitment_pipeline.py`:

- `workflows/vacancy_graph.py`: explicit full preparation → vacancy drafting → staff applies proposal →
  optional salary research → staff applies or dismisses research → scorecard → staff review/application/
  approval → mandatory questions and optional interview questions queued independently → staff publishes questionnaire / saves interview set in either order → ready.
  Each agent stage has its own checkpointed route and durable worker task. No mandatory rules skips questions.
  Existing brief-only scorecard preparation remains available without opting into the full plan.
- `workflows/screening_graph.py`: inspect → extraction task (parser/OCR/evidence validation) →
  matching task (rating/citation validation and Decimal calculation) → recommendation task → ready
  for staff review, retaining complete/partial scoring and separate mandatory eligibility.

These graphs dispatch the existing durable worker jobs. They run again on committed completion,
verified human approval/publication, or an explicit recovery request. They do not perform model
calls in request transactions and do not occupy workers while waiting for humans. Waiting states
are terminal event boundaries in each invocation, not an in-memory blocked process. A LangGraph
checkpoint is loaded on the next invocation, while domain stage records reconcile completed work.

### Rollout and operation

1. Keep automation disabled until migrations are applied: `RECRUITMENT_AUTOMATION_ENABLED=false`.
2. Run `docker compose run --rm backend uv run --locked alembic upgrade head`.
3. Set `RECRUITMENT_AUTOMATION_ENABLED=true` in the shared root `.env`.
4. Run `docker compose up -d --build backend worker frontend`.
5. Save a complete new role brief: scorecard generation queues automatically. Review and apply
   its proposal, then explicitly approve. Mandatory questions generate automatically after approval;
   review and publish them. Assigned HR and hiring managers retain the same authority.
6. A new unique resume submission queues a screening run atomically with its original file and
   receipt. Replays/identical-file duplicates do not queue a second run. The candidate receives an
   immediate acknowledgement; progress and results are internal to assigned staff.
7. Open the staff vacancy/resume pages for **Automatic recruitment workflow** status. Failed or
   blocked runs offer **Resume / retry**. Existing manual controls are deliberate reassessments;
   active workflow jobs cannot be duplicated by a different request key.

The safe default in application/Compose settings is off; `.env.example` advertises explicit opt-in.
No migration scans or processes old vacancies, applications, uploads or queued jobs. Deliberate
manual generation/reassessment attaches a run going forward. Previously queued jobs without a run
finish normally. Disabling automation pauses automatic transitions; resume explicitly after enabling.
Missing provider configuration or unavailable inputs mark a run blocked. No staff assignment means
a saved candidate upload remains blocked until assigned staff explicitly resumes it.

### Persistence, scope and recovery

`recruitment_runs` stores numeric run identities, pinned configuration/document/application
references, actor, current task, staff-selected preparation options and stage-completion references. Checkpoints retain reference-only execution state. `recruitment_checkpoints` stores private
LangGraph checkpoints and pending writes. No public checkpoint endpoint exists. The transactional
saver buffers LangGraph executor writes, then persists them on the invoking SQLAlchemy thread in
the SAME transaction as domain changes and next-stage enqueue. A crash before commit rolls back
both; a committed stage is reconciled before dispatching further work. The worker's lease token
still fences all result completion. Stable stage keys and unique run scopes prevent duplicate work.
External provider requests can repeat after uncertain network/crash outcomes; usage may be unknown.
This is not exactly-once provider execution or a billing guarantee.

Every candidate uses an independent screening run and application-pinned approved configuration.
Replacements get new runs; historical results remain labelled superseded. Mandatory answers and
DISC never contribute matching points, nor block extraction/matching. Quality Validation is
postponed; existing deterministic validations remain mandatory. Vacancy Drafting, RAG, salary
research, ranking, automatic rejection, follow-up questions and scheduling remain outside this step.

New staff APIs (role + vacancy assignment required):

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/staff/vacancies/{vacancy_id}/pipeline-runs` | Last 100 private run summaries; no raw checkpoints. |
| POST | `/staff/vacancies/{vacancy_id}/pipeline-runs/{run_id}/resume` | CSRF-protected, row-locked recovery/reconciliation. Repeated calls reuse active work. |

Manual revisions remain explicit and use their existing idempotency keys and immutable proposal
history. Resume/retry creates a fresh stage attempt identity only after a terminal failure; it does
not rewrite the failed job. No automatic application configuration migration occurs.

Step 13 validation: backend regression suite 739 passed/3 skipped; five focused graph tests
passed, including both human-gate branches and automatic extraction/matching. Docker image
build and six containerised graph/migration tests passed. Frontend lint/build and synthetic
Chrome workflow-status/recovery/mobile checks passed. Providers were mocked; no live paid calls,
production migrations, historical backfills or existing-data resets were performed.

## Step 14 — screening recommendations and staff outcomes (implemented)

Open **Applications → choose an assigned vacancy**. One filtered list of applications sits on
top; selecting one opens a single review that reads top to bottom: points and rationale,
mandatory eligibility (with the candidate's answers), cited strengths and criterion-linked gaps,
quality check, the resume with its evidence and matching, DISC and IQ, the human decision and
its history, then tools to re-run the recommendation or evidence extraction. Previous/Next in
the review header moves through the filtered list.

| Review category | Meaning and precedence |
| --- | --- |
| Processing issue | Technical failure, inconsistent or superseded inputs; no suitability judgement. Eligibility warnings are retained. |
| Requirement check | At least one mandatory answer is unknown/not met, even with strong matching points. |
| Priority review | Supported role alignment merits prompt human attention. |
| Standard review | Normal consideration, including significant uncertainty with explicit gap explanations. |
| Lower match | Assessed evidence supports limited role alignment; missing evidence alone is insufficient. |

Backend checks own the first two routing boundaries. Technical inputs bypass the suitability LLM.
For valid inputs the agent receives the pinned JD/responsibilities/seniority, approved criterion
weights/descriptions/anchors, saved ratings/calculations/coverage, evidence and sources, separate
eligibility and the allowed categories/JSON schema. It must not change points or resolve unknowns.
Lower-match basis IDs must identify assessed, cited criteria below the highest anchor; this guard
is not a numeric category threshold. The model judges role-specific significance in its explanation.
Quotation/schema checks establish structural source support, not semantic correctness or fairness.
The separate Quality Validation Agent remains postponed. DISC is never supplied to this agent.

New uploads with recruitment automation enabled continue from matching into `resume.recommend`.
Manual requests for existing results are explicit; there is no historical backfill or paid bulk run.
Retries of a failed recommendation retain the saved matching result. Source/eligibility changes
mark earlier recommendations outdated; an assigned staff member must request a fresh recommendation.
A failed job or missing valid matching result appears deterministically as Processing issue even
when no AI recommendation could be saved. Scoring and mandatory eligibility remain unchanged.

Human Shortlist / Hold / Reject requires a nonblank reason, explicit confirmation and the exact
`review_context` returned by GET review. The backend rejects changed inputs; decisions are separate
append-only records, not edits to AI recommendations or candidate answers. Staff may override an
AI suggestion. Technical failures may be manually reviewed with a null recommendation reference.
Later document, matching or eligibility changes flag earlier decisions as based on changed inputs.
Both HR and hiring managers require an active vacancy assignment; administrator status alone does
not bypass it. Candidates cannot access these internal review APIs.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/staff/vacancies/{vacancy_id}/review-queue?limit=25&offset=0` | Paginated application-order queues; category/decision filters and counts cover the displayed page, not a suitability ranking. |
| GET | `/staff/applications/{application_id}/review` | Recommendation/history, freshness, separate eligibility, points, source context and decision history; includes the confirmation context. |
| POST | `/staff/applications/{application_id}/recommendation-jobs` | CSRF + idempotency; body `screening_result_id`; returns a queued job and reported usage. |
| POST | `/staff/applications/{application_id}/decisions` | CSRF + idempotency; recommendation reference, unchanged review_context, outcome, optional remark and confirmed=true. |

Use the existing `GET /staff/jobs/{job_id}` to inspect recommendation job status and tokens.
`screening_recommendations` and `screening_decisions` preserve proposal/decision history, with
integer IDs and timestamps at the end. PostgreSQL/ORM guards reject history update/deletion.
Workflow transitions remain in `audit_events`; each actual recommendation provider call
gets its own `llm_calls` record. Unknown usage remains null; technical bypasses use no model tokens.

Build the changed services, apply the forward migration explicitly, then start them:

```sh
docker compose build backend worker frontend
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d backend worker frontend
```

The new migration is `0016_screening_review`. These commands are instructions for your development
database; implementation checks use fresh isolated test databases. No extra environment variables
or dependencies are needed. In Postman use **Screening review** after staff login: GET Review detail,
request a recommendation only when intended, poll Recommendation status, then GET Review detail
again before confirming a human decision. Keys/CSRF are automatic. Writes are explicit opt-ins;
retain keys for retries and use `new_idempotency_key=true` for a genuinely new operation.

Automated model responses are mocked. No live-provider quality acceptance or paid call is implied;
source-supported category explanations still require human review before hiring outcomes.

Step 14 verification: 757 backend tests passed, with 3 SQLite-only trigger checks skipped (their
PostgreSQL variants ran). Twenty-two focused migration/worker/graph checks passed in the backend
Docker image using a fresh test database. Frontend lint/build and synthetic Chrome category,
filter, confirmation/history, queued-status and mobile-layout checks passed. LLM responses were
mocked; no live paid provider call or development-database migration was performed.

## Step 16 — staff Documents and pgvector RAG foundation (implemented)

**UI change:** the standalone staff **Documents** page and its navigation tab have been removed.
Staff upload PDF/DOCX files, or pick earlier uploads, from **Project context** on a draft vacancy's
Role brief tab (see *Vacancy project context*). The `/staff/documents` API below is unchanged and
still provides replacement, preview, download, archive, reindex and retrieval preview (Postman
**Documents** folder); those controls no longer have a dedicated page.
Original files are stored as PostgreSQL BYTEA separately from metadata. Only the uploader can
list, read, replace, archive, index or retrieve a document; neither another staff account nor an
administrator has an implicit bypass. Candidates cannot access this library. Cross-staff sharing
remain future work; vacancy-form document selection and inline upload are implemented.

A new upload atomically queues an allowlisted `library.index` job, then returns an acknowledgement.
The existing Python worker runs bounded parsing and Unicode-safe token chunking. Existing lease,
retry, deadline and fencing controls apply. Library jobs have no vacancy/application: migration
0017 allows a null vacancy only for this task type and adds a scoped partial unique request index.
Existing recruitment task scopes remain mandatory. No fake vacancy or recruitment run is created.

### Local Qwen embedding and reranking

Selected: `Qwen/Qwen3-Embedding-0.6B` (1,024 dimensions) and `Qwen/Qwen3-Reranker-0.6B`.
The separate native macOS service in `model_service/` loads both once, outside the backend Docker
image. PyTorch selects Apple MPS when available, otherwise CPU; compatibility/speed must be tested
on the actual host. Float32, small batches and one concurrent request limit memory use.

Configure the shared root `.env` (never commit the real key):

```env
EMBEDDING_PROVIDER=local_qwen
EMBEDDING_MODEL=Qwen/Qwen3-Embedding-0.6B
EMBEDDING_DIMENSIONS=1024
RERANK_PROVIDER=local_qwen
RERANK_MODEL=Qwen/Qwen3-Reranker-0.6B
RAG_RERANK_ENABLED=true
LOCAL_MODEL_BASE_URL=http://host.docker.internal:8020
LOCAL_MODEL_API_KEY=<random-private-key-at-least-32-characters>
LOCAL_MODEL_TIMEOUT_SECONDS=90
LOCAL_MODEL_DEVICE=auto
LOCAL_MODEL_BATCH_SIZE=2
LOCAL_MODEL_MAX_TOKENS=2048
RAG_CHUNK_SIZE=512
RAG_CHUNK_OVERLAP=64
RAG_RETRIEVAL_TOP_K=12
RAG_FINAL_TOP_N=5
RAG_CONTEXT_MAX_TOKENS=4000
RAG_UPLOAD_MAX_BYTES=10485760
RAG_MAX_TEXT_CHARS=200000
RAG_MAX_CHUNKS=1000
```

From the repository root, start the native service in a dedicated terminal:

```bash
cd model_service
uv sync --locked
uv run --locked python run.py
```

First launch downloads both public model repositories into Hugging Face's normal cache outside
Git. Allow several GB of free disk space and internet access. Later launches reuse the cache.
Keep the terminal running. This uses local inference, not a hosted paid model API.
The service binds port **8020** on `0.0.0.0` for Docker Desktop access, requires a private bearer
key, disables docs/access logs and must not be exposed through ngrok. Restrict host network access
with your firewall as appropriate. Run one process, without reload or extra Uvicorn workers.

In another terminal, from the repository root:

```bash
docker compose up -d backend worker frontend
```

Compose forwards only the model URL/key/timeout to backend and worker; no key reaches the browser.
Existing migration 0017 must be applied explicitly if not yet installed; the Qwen adapter adds no
new migration. Native backend users override `LOCAL_MODEL_BASE_URL=http://127.0.0.1:8020`.
Explicitly reindex old uploads (`POST /staff/documents/{id}/reindex`, or **Retry** on a vacancy's
Project context item), wait for Ready, then select documents and use retrieval preview via the API. Historical documents are never automatically reprocessed by this setup.
Your frontend/ngrok address stays unchanged.

Embedding uses Qwen last-token pooling and L2 normalisation, with a retrieval instruction only for
queries. Documents remain plain text. Reranking uses query/passage yes/no logits and returns a
validated permutation of the retrieved passages; passage relevance is not applicant ranking.
Each model's tokenizer checks input limits; overlong inputs fail rather than truncate silently.
Busy/unavailable embedding requests use existing bounded worker retries. Synchronous search returns
safe errors. The overall job deadline still applies; measure hardware speed before increasing
`JOB_MAX_RUNTIME_SECONDS` for larger files. Missing credentials leave processing configuration-blocked.
Private service endpoints are authenticated GET `/health`, POST `/embed` and POST `/rerank`.
Existing staff APIs, document ownership and CSRF remain unchanged.

Scanned or mixed scanned/text PDFs are **Scanned pages need OCR**, never silently indexed as
complete. This step does not call the resume OCR LLM for project files; an explicit OCR integration
is still needed for scans. Empty, malformed, truncated or excessive source text fails safely.
The shared validator rejects encrypted files, active content and unsafe DOCX archives, but it is
not antivirus scanning (`security_status=validated_unscanned`).

Chunk windows use the explicit `cl100k_base` tokenizer, with source segment/location/page and exact
character offsets. This is a chunking configuration, not a claim about the embedding model's
billable tokenizer. Vocabulary is cached at image build, so processing needs no vocabulary download.
Reported usage is never estimated from these chunk counts. Size/overlap, counts and dimensions are
validated; final counts cannot exceed retrieval top-k. PDF page references are real; DOCX references
use paragraph/table/header/footer paths rather than invented page numbers.

### Retrieval and publication behaviour

After the local service is configured and running, reindex explicitly. Each generation retains its
embedding provider/model/dimensions, tokenizer and chunk parameters. Changing those inputs blocks
use of incompatible indexes until reindexing; changing retrieval counts does not require it.
The pgvector column is dimension-unbounded at DDL level with per-row dimension checks; no default
embedding dimension is assumed. Exact cosine search is implemented. Model-specific fixed-dimension
HNSW/IVFFlat indexes are deferred until model selection and measured need.

Retrieval accepts explicitly selected document IDs and a query. Ownership, active version, Ready
status and embedding profile are checked before query embedding, inside SQL before similarity
ordering/limiting, and again after external operations. A changed source/index returns 409.
Results contain source text, original filename/version, chunk/location/page references and cosine
similarity (not confidence). Final passages obey the configured token budget. Reranking is optional,
enabled in the local Qwen configuration, and retains a provider-independent extension point; enabling it without an adapter/model
returns 503 rather than quietly skipping it. It cannot enlarge the authorised candidate set.

Replacement immediately excludes the earlier version, preserving its original bytes and index
history. Reindex clears the active publication pointer before work starts; failure never publishes
a partial vector set. Completion inserts all chunks/vectors and publishes the current index in the
same fenced transaction as job/audit completion. Stale workers cannot overwrite newer publication.
Archive immediately excludes all versions from access/retrieval; no delete endpoint exists.

`library_model_calls` records actual embedding request purpose, provider/model, job/attempt and
input/total tokens using short independent transactions. Local usage is actual attention-mask token counts including query instructions and excluding padding, not hosted billing usage. Missing usage stays null; text,
query content and credentials are not logged. Calls may repeat after uncertain failures/crashes,
so accounting is not a complete billing guarantee. Query embeddings have no background job ID.
The existing chat `llm_calls` table is unchanged. Document-job status adds `embedding_calls`.

### Tables and APIs

New tables: `library_documents`, `library_versions`, `library_contents`, `library_receipts`,
`library_indexes`, `library_chunks`, `library_embeddings` and `library_model_calls`. Integer IDs
start at 1; timestamps are at the end. Sources, upload receipts and index generations have append-only
history guards. Active document archive uses soft deletion. SQLAlchemy/SQL operations live in
`crud/library.py`; business rules/transactions remain in library/indexing/retrieval services.

All paths below start with `/staff/documents`; staff sessions are required, and writes/preview search
require CSRF. Upload, replacement and reindex require an automatically retained Idempotency-Key.

| Method | Suffix | Purpose |
| --- | --- | --- |
| GET | empty | Paginated private document list and configuration status. |
| POST | empty | Multipart file upload and atomic indexing enqueue. |
| GET | `/{document_id}` | Version and processing history. |
| POST | `/{document_id}/versions` | Upload a replacement, retaining older versions. |
| GET | `/{document_id}/versions/{version_id}/download` | Private attachment download. |
| GET | `/{document_id}/versions/{version_id}/preview` | Parsed chunk/source preview, including configuration-blocked files. |
| POST | `/{document_id}/archive` | Soft archive and immediate retrieval exclusion. |
| POST | `/{document_id}/reindex` | Explicit indexing attempt with current settings. |
| GET | `/{document_id}/jobs/{job_id}` | Scoped job status and actual embedding call records. |
| POST | `/retrieval-preview` | Selected-document source retrieval; no vacancy drafting. |

### Explicit setup and validation

Compose preserves PostgreSQL 17, the existing data directory and named volume. It uses the verified
multi-architecture `pgvector/pgvector:0.8.7-pg17-bookworm` image pinned to a digest. Do not change the
major version or remove/reset an existing volume. Apply migrations explicitly; startup does not.

```sh
docker compose config --quiet
docker compose build backend frontend
docker compose stop backend worker
docker compose up -d --wait postgres
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d backend worker frontend
```

Migration `0017_document_rag` installs `vector` and adds the library tables/scope constraints; the
migration role must have permission to create the extension. A missing extension binary means the
PostgreSQL service is still using an image without pgvector. For local host execution, run
`cd backend && uv sync --locked` after dependencies change. Model selection can remain blank while
testing uploads and text previews. Use the **Documents** Postman folder for the same flow.

No vacancy drafting, salary research or candidate RAG is included. Default automated tests mock
model responses. Local Qwen adapters are implemented; scanned-file OCR and ANN performance tuning
remain future work. Synthetic live checks do not establish quality for real company documents.

Step 16 validation: full backend suite **780 passed, 4 skipped** with automation disabled only in
its isolated test subprocess. The four skips are SQLite variants of PostgreSQL-only guards; the
PostgreSQL variants ran. Containerised RAG/worker/graph/populated-migration checks **48 passed,
1 skipped**. Additional optional-reranking and unknown-usage checks passed with synthetic adapters.
Frontend lint/build and Chrome checks passed for upload, pending configuration, source preview,
replacement history, archive confirmation, administrator navigation and mobile layout. Postman
JSON/scripts passed automatic CSRF/request-key checks. A separate pgvector Compose database retained
original bytes and vector search results after restart. All model calls were mocked; no live paid
embedding/OCR/reranking requests, development-database migrations, volume resets, commits or pushes
were performed. Use `RECRUITMENT_AUTOMATION_ENABLED=false uv run --locked pytest` with a NEW empty
`TEST_DATABASE_URL` to isolate tests from an enabled development automation setting.

Local Qwen verification: backend regression suite **791 passed, 4 skipped** against a fresh isolated
PostgreSQL/pgvector database; native service contract/concurrency tests **2 passed**. An opt-in
synthetic live test passed indexing, query embeddings, pgvector retrieval, reranking and persisted
actual input-token counts. Both real models ran on Apple MPS, returned 1,024-dimensional embeddings
and ranked the relevant synthetic passage first. Docker-to-native authenticated health returned 200.
No real project/candidate documents were processed and the development database was not migrated
or reindexed. Run the opt-in check only with a NEW test database and a running native service:
`cd backend && LOCAL_QWEN_LIVE_TESTS=true RECRUITMENT_AUTOMATION_ENABLED=false uv run --locked pytest tests/test_local_models_postgresql.py`.
The model service uses its own `model_service/pyproject.toml` and `uv.lock`; default tests never
download weights or invoke live inference. Real-document retrieval quality and sustained concurrent
load remain to evaluate. The native model service must be running separately from Compose.

## Vacancy project context (Step 16 follow-up, drafting agent pending)

The Role brief tab of a draft vacancy has a **Project context (optional)** card with
**Select from previous uploads** (searchable, paged picker) and an **Upload PDF/DOCX** drop bar.
Upload reuses the existing document library pipeline
(`POST /staff/documents`: validation, private storage, indexing job, CSRF and Idempotency-Key), then
selects the new document. No document table, file copy or second upload path exists.

- **Persistence:** `vacancy_context_documents` references the configuration, library document and
  the pinned `library_versions` row. A partial unique index allows one active selection per document;
  removed rows are soft-deleted with `removed_by`, so history survives. Selections survive refresh.
- **States:** each item reports `ready`, `processing` (polled every 4s), `failed` / `needs_ocr` /
  `awaiting_configuration` / `reindex_required` (Retry calls the existing reindex API), `outdated`
  (a newer version was uploaded; **Use version N** re-pins explicitly, never automatically) or
  `unavailable` (archived/missing).
- **Removal:** removes the reference only. The library document is not archived.
- **Privacy:** only the document owner can select or re-pin it, and the owner check runs server-side
  on every call. Other assigned staff see a redacted "Private document" row (no name, size or
  content) and may only remove it. Selecting never grants access.
- **Drafting readiness:** `drafting.mode` is `brief_only` with no selections and `documents`
  otherwise; `inputs_ready` is true only when every selection belongs to the requester and its
  current index is Ready. Removing all selections explicitly allows drafting from the brief alone.
- **Agent hand-off (service layer, `services/vacancy_context.py`):**
  - `retrieval_query` builds a query (≤4,000 chars) from title, seniority, employment type, location,
    role brief and responsibilities.
  - `snapshot` freezes configuration revision, selection, document, version and index-job IDs.
  - `problems` detects edited briefs, changed selections, archived or inaccessible documents and
    newer versions before results are applied.
  - `retrieve` searches only the frozen, authorised versions through `project_retrieval` and rejects
    passages from any other version.
- **Drafting integration:** Step 17 implements the Vacancy Drafting Agent; `drafting.available` is
  `true`. Selected inputs must still be Ready and authorised. Scorecards continue to use the
  reviewed saved role brief, not raw project files.
- **Unchanged:** manual editing, approved-version immutability (selections on approved or archived
  versions are read-only, 409), staff approval, CSRF, audit history and token accounting. Selections
  do not change the configuration `revision` and are not copied into a new draft.

Audit actions: `vacancy.context_selected`, `vacancy.context_removed`, `vacancy.context_repinned`.
Files: `models/`, `schemas/`, `crud/`, `services/` and `api/routes/` `vacancy_context.py` (router
registered explicitly in `main.py`), `alembic/versions/0018_vacancy_context.py`,
`frontend/src/components/project-context.tsx`.

All paths start with `/staff/vacancies/{vacancy_id}/versions/{version_id}/context-documents`. They
require an HR/hiring-manager session with an assignment to the vacancy. Writes require CSRF.

| Method | Suffix | Purpose |
| --- | --- | --- |
| GET | empty | Selections, states and drafting readiness. |
| POST | empty | Select own document `{"document_id": n}`; idempotent; max 20. |
| DELETE | `/{selection_id}` | Remove the selection only; idempotent. |
| POST | `/{selection_id}/use-latest` | Re-pin an outdated selection to the latest version. |

Apply the migration explicitly:
`docker compose run --rm --no-deps backend uv run --locked alembic upgrade head`
or `cd backend && uv run --locked alembic upgrade head`. Postman: **Project context** folder
(`allow_context_changes=true`, `vacancy_id`, `version_id`, `library_document_id`).

Validation: full backend suite **809 passed, 5 skipped** on a fresh isolated PostgreSQL/pgvector
database (`RECRUITMENT_AUTOMATION_ENABLED=false`); skips are SQLite variants of PostgreSQL-only guards.
New tests: `test_vacancy_context.py` (SQLite and PostgreSQL) covers persistence, CSRF, private
redaction, removal without archive, approved/archived read-only, limits and both staff roles;
`test_vacancy_context_postgresql.py` covers Ready gating, frozen snapshots, scoped retrieval, stale/
archived/edited sources and brief-only drafting. Migration upgrade → `alembic check` → downgrade →
upgrade passed on a temporary database. Frontend lint, typecheck and build passed; Chrome checks with
mocked API responses covered states, picker, inline upload (CSRF + Idempotency-Key) and removal. Model
calls were mocked; no live paid calls, development-database migration, commits or pushes.

## Step 17 — AI vacancy proposals and interview questions (implemented)

Staff Vacancies → select/create a draft → **Role brief** now offers **Draft with AI** alongside
manual editing. Enter a short sentence and optionally select/upload project documents using the
existing Project context panel. All selected documents must be Ready and owned by the requester;
remove blocked selections to draft without documents. Saved role fields and the short brief become
the retrieval query. The existing Qwen embedding/reranker searches only these frozen authorised
versions/indexes. Actual drafting uses the existing Alibaba chat model through LangChain.

The proposal uses **About the Role, Key Responsibilities, Essential Requirements, Nice to Have
and Skill Tags**. Employment details now come from the structured role brief itself (seniority,
employment type, location, **work mode** and **salary range**), so the former "confirmed company and
employment facts" form was removed. Unknown details remain missing-details questions. No degrees,
minimum years, company policies or benefits should be invented. Junior/senior expectations differ.
Structured role metadata (including work mode: on-site/hybrid/remote) can fill blanks only when
explicitly supported by staff brief/revision text; it cannot overwrite existing saved metadata.
**Salary range:** staff may enter it manually, or use the separate Market salary research panel.
Ordinary vacancy drafting preserves saved compensation and cannot invent or apply an estimated range.
Research proposals require source evidence, deterministic validation and explicit staff review when
applying to a draft. Historical unsourced estimates remain visible but are not applied. Human review
is required: prompts/schema/source checks do not establish semantic accuracy or fairness.

Generate → monitor queued/running/failed status → inspect proposal and assumptions
and quotations → request plain-language revisions → confirm review → **Apply proposal to draft**.
Apply only places the proposal's title, structured JD and responsibilities into the role-brief form
(nothing is saved); staff review or edit the wording and click **Save role brief**. That save applies
the proposal: it saves the form as-is, clears this draft's old scorecard and records a receipt.
It never changes an approved configuration.
With `RECRUITMENT_AUTOMATION_ENABLED=true`, saving an applied vacancy proposal automatically
queues scorecard drafting through the existing LangGraph once title, JD, responsibilities, seniority,
location and employment type are complete. Saving a complete manual role brief uses the same path.
If details are missing, complete them and Save role brief; no separate preparation button is needed.
Repeated Apply/Save callbacks reuse active work for that revision. Explicit preparation plans keep
any configured salary-review stage before scorecard generation. Disabled automation queues nothing. Approval/publication
still requires assigned HR or hiring-manager action. No generation occurs on keystrokes.

For interviews, select an **approved configuration** → **Interview questions**. Choose 1–15
questions; leave application ID blank for role-level preparation or supply an application pinned
to that exact configuration. Inputs contain approved role/seniority/responsibilities/criteria/anchors,
not candidate personal data or inferred answers. Sets include topic, purpose, linked criterion IDs,
illustrative expected indicators and optional follow-ups. Review/revise, explicitly save and copy.
Saved history is retained; a revision generates a new set. This is separate from mandatory-rule
Yes/No questionnaires, eligibility, screening scores, recommendations and hiring decisions.
No interview evaluation, scheduling or invitations are added.

New code: `agents/vacancy_drafting.py`, `agents/interview_drafting.py`, shared bounded
`agents/drafting_common.py`; readable dynamic templates in `prompts/`; `schemas/drafting.py`,
`crud/drafting.py`, `services/drafting.py`, `api/routes/drafting.py`, and staff `DraftingPanel`.
New `vacancy_draft_applications` receipts and `interview_question_sets` use integer IDs with trailing
timestamps and immutable content history. Proposals remain in existing immutable job results.
Migration **0019_ai_drafting** follows the existing 0018 project-context migration; no older migration
is rewritten. **0021_vacancy_work_mode_salary** adds optional `work_mode` and `salary_min`/`salary_max`/
`salary_currency`/`salary_period` to vacancy configurations (existing rows stay empty; datetimes are
moved back to the end transactionally), and **0022_llm_call_column_order** restores the datetime-last
column convention on `llm_calls` after 0020. **0023_vacancy_cgpa_experience** adds optional
`min_cgpa` (0.00–4.00, two decimals) and `min_experience_years` (0–50) with the same datetime reordering.
These thresholds are staff-only role context: editing them retires the draft scorecard, the scorecard
agent turns each set value into one exact single-condition mandatory rule, and vacancy drafts must state
no CGPA/GPA or numeric years-of-experience thresholds in generated prose; staff enter these separately (checked deterministically,
`threshold_mismatch`). Drafts also return a **Tech Stack**: `project_tech_stack` (technologies named
verbatim in the selected project passages, else `unsupported_project_tech`) and `common_tech_stack`
(typical for the title/seniority, flagged as assumptions). Both render into the applied JD. Salary-only edits keep a draft's scorecard; work-mode edits
are role context and retire it like other role changes. Approved roles show work mode and salary to
candidates when set. No new environment variables, providers or dependencies are needed.

APIs under `/staff/vacancies/{vacancy_id}/versions/{version_id}/drafting`:

| Method | Suffix | Behaviour |
|---|---|---|
| POST / GET | `/{kind}/jobs` | Generate/revise or list history; kind is vacancy/interview. |
| GET | `/{kind}/jobs/{job_id}` | Scoped status, safe errors, token accounting and proposal. |
| POST | `/vacancy/jobs/{job_id}/apply` | Explicit reviewed application to the current draft. |
| POST | `/interview/jobs/{job_id}/save` | Explicit reviewed question-set save. |
| POST | `/prepare` | Submit a complete draft to the existing preparation workflow. |

Generation requests use current `revision`, optional `parent_job_id` plus `instruction` for revisions,
`short_brief`, `question_count` and optional `application_id`. The legacy `facts` object is still
accepted for compatibility but is no longer sent by the UI or used in prompts.
Apply/save/prepare require current `revision` and `review_confirmed=true`. POSTs require staff cookies
and CSRF; generation also needs an idempotency key. Postman **AI Drafting** injects CSRF/request keys.
Keep keys for uncertain retries; use a fresh key for a changed request. Existing configurations and
source/parent references are server-scoped; client-supplied identities are never accepted.

Jobs reuse single-attempt validation/retries, leases, transactional completion and per-request `llm_calls`
usage, including retained historical calls. Model requests hold no database transaction and external tracing remains
disabled. Changed role revisions, document selections, archive/replacement/reindex or revoked access
make proposals stale/unusable; sources are never silently replaced. Document-backed proposals are
private to their requester until explicitly applied, including through generic job-status APIs.
Uncertain external calls may repeat after crashes; saved results/receipts remain unique per job.
All tests use synthetic providers/documents; do not bulk-generate historical records.

Apply pending migrations explicitly and recreate the worker to load its new task registry:

```bash
docker compose build backend frontend
docker compose stop backend worker
docker compose up -d --wait postgres
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d backend worker frontend
```

Keep the native Qwen service running when using selected project documents. Brief-only drafting
does not require Qwen. No live paid chat calls are made by the implementation tests; real proposal
quality, retrieval relevance and sensitive-content redaction need staff acceptance review.

Step 17 validation: full backend regression suite **820 passed, 5 skipped** on a fresh isolated
PostgreSQL/pgvector database. After final source fencing/provenance changes, the focused drafting,
API and pipeline suite passed **18 tests**, including application pinning, source replacement,
private proposal access, unique completion and immutable question history. Frontend lint/build
and Chrome browser checks passed for generation, revision, reviewed application, explicit
preparation, interview save/copy and mobile overflow. Docker loaded all four new worker handlers;
Compose configuration, Postman JSON/scripts and diff checks passed. Model responses/documents
were synthetic: no live paid requests, real-document processing, development migrations, data
resets, historical migration rewrites, commits or pushes. The isolated test volume is retained.

Model-output diagnostics: migration `0020_llm_validation_errors` adds nullable `llm_calls.validation_errors`. Vacancy/interview drafting records bounded safe error codes and field paths for each rejected call, including retained historical calls, and displays them in proposal history. No raw output, prompts, source content or arbitrary error messages are retained. Historical calls remain NULL. Apply migrations explicitly before restarting the updated backend/worker.

Historical saved vacancy proposals retain their existing source quotations. The current generation path uses backend-attached passages as described below; generated descriptions may paraphrase faithfully.

Citation diagnostics now distinguish `unknown_chunk_id` from `quote_not_found`, with original zero-based array positions (for example `citations.2.quote`). The safe diagnostics are retained in `llm_calls.validation_errors` and shown in the existing proposal-history UI. Legacy stored-quotation validation remains exact; new model responses select IDs only. Quotations and document text are not included in diagnostics. Old error records are not rewritten.

Vacancy drafting source selection: the current provider output contract contains `citations: [{"chunk_id": 123}]` only. The backend resolves IDs against the retrieved passages, deduplicates IDs, and attaches original passage text in the existing stored/API `quote` field. Unknown IDs fail immediately without automatic repair. Prior saved proposals remain readable with their original quotations; no historical rows are rewritten. Source selection does not prove semantic correctness, and drafts require staff review.

Vacancy role-setting ownership: seniority, location, employment type and work mode are staff-controlled form fields. They are included in the AI input context but excluded from the model output schema/example. Missing settings are listed for staff confirmation. Applying a proposal preserves these fields, including blanks, and ignores role metadata in historical AI proposals. Salary handling remains separate and unchanged.


## Step 18 — Market salary research (implemented)

**Flow:** saved staff role → explicit research request → LangChain model tool calls →
two validated Tavily Basic Search queries →
public excerpts with source URLs/dates → Salary Research Agent interpretation → deterministic
normalisation and range → assigned HR/hiring-manager approval → explicit apply to a draft.
The vacancy page's **Market salary research** panel accepts a years-of-experience range, currency,
pay period and optional internal salary band. Staff confirm the saved public role details can be
searched; private JDs, project documents, applicant data and internal bands are never search inputs.
Public title/seniority/location/employment settings are read from the saved role, not supplied user IDs.
This workflow is independent of screening and never changes candidate scores, DISC or outcomes.

### Tool and cost controls

- `app/tools/tavily_search.py` exposes a LangChain StructuredTool named `tavily_basic_search`.
  The chat model uses `bind_tools()` and returns native `AIMessage.tool_calls`. Before executing any
  search, the backend validates the entire plan: only this tool, exactly the frozen public queries,
  unique call IDs, no extra arguments. Each tool result becomes a matching `ToolMessage` for the
  interpretation request. There is no unrestricted tool loop or automatic fallback to direct searches.
  Tool selection consumes one additional recorded model request per worker attempt, even when search
  returns no usable evidence. Interpretation calls retain separate token records; external tracing
  and hidden retries remain disabled. Live Alibaba deployment tool-call support remains unverified.
  The Salary Research Agent invokes a bounded set of server-built queries; there is no unrestricted
  tool loop. Future tools can use this folder without expanding this tool's permissions.
- A server-side `TAVILY_API_KEY` is required. The root `.env` contains an empty placeholder; set your
  own key privately. No additional Python SDK or paid built-in Alibaba search is enabled.
- Basic search only, two queries per research request, five results per query, disabled automatic
  search parameters/answer generation/raw page content. Advanced Search, Research, Extract, Crawl
  and automatic paid fallback are not used. The Alibaba interpretation call still consumes tokens.
- `TAVILY_MONTHLY_SEARCH_LIMIT=1000` is an atomic, conservative **local** UTC-month call-reservation
  cap (set 0 to block search). It is not a billing reconciliation or a guarantee of remaining Tavily
  credits: other applications using the same account and uncertain network calls also matter.
  Keep the Tavily account on its free Researcher plan and **pay-as-you-go disabled** for a provider-side
  hard stop. One Basic call is currently one credit; the provider may change its plan/terms.
- `research_tool_calls` records every attempted request, safe status/error and reported credits when
  available (NULL means unknown), with public source snippets only. Each outbound call reserves a
  budget slot first; uncertain calls are not refunded locally. Successful searches are reused within
  that job after worker retries. Crashes can cause external requests to repeat; no exactly-once
  provider billing claim is made. `llm_calls` separately records model requests and token usage.

### Evidence and calculation rules

- Excerpts are explicitly labelled **search excerpts**, not verified full pages. Only URLs returned by
  this job's searches are accepted; no arbitrary URL-fetch tool is exposed. Publication dates are
  preserved when provided, otherwise unknown. Retrieval date is recorded separately.
- Structured extraction requires source IDs, a matching quote with numeric range, explicit currency
  and monthly/annual period, compensation basis, comparability rationale and limitations. Unsupported
  numbers/references fail validation. The model's semantic comparability judgment still
  needs staff review; a valid quotation does not establish market accuracy.
- Only comparable, explicit positive **base/basic pay**, same-currency samples enter the range.
  Total compensation/unspecified basis, other currencies and duplicate source hosts are excluded.
  At least `SALARY_MIN_SOURCES=2` distinct source hosts are required (configurable 2–5). Host deduplication does not prove
  that publishers are independent or that syndicated listings are distinct observations.
- The LLM proposes the final positive minimum/maximum in the requested currency/pay period,
  cites accepted salary-source IDs and explains its judgement about role/experience/location relevance.
  The backend validates ordered amounts, units, source support and the minimum publisher count;
  unsupported proposals fail validation and are never silently replaced by a median.
- Backend Decimal arithmetic converts monthly/annual source periods and calculates median endpoints
  as a **reference benchmark only**, with signed differences from the AI proposal. The benchmark does
  not set the approved/applied salary. No FX, hourly conversion, automatic experience uplift or invented
  sample is used. Insufficient evidence returns NULL proposal endpoints and cannot be applied.
- Historical research retains its original stored median-based proposal and is labelled historical in
  the UI. New queued executions use the current output contract. No historical results are rewritten.
- Internal-band conflicts are calculated deterministically and require explicit acknowledgement. Comparison limits come from the saved Define the role salary; there are no separate internal-band inputs. Comparison is skipped if either limit is missing or currency/pay period differs.
  Research expires for review after `SALARY_RESEARCH_FRESH_DAYS=30`, or immediately when its pinned
  role/revision changes. Older sources may still be outdated; inspect dates and limitations.
- Both assigned HR and hiring managers can apply/dismiss. Applying requires explicit review confirmation and a
  draft configuration; there is no separate Approve research action. Existing salary is never automatically overwritten; scorecard/role fields are
  preserved. Approved configurations and historical proposals/reviews are immutable.
- Ordinary vacancy drafting no longer invents or auto-applies unsourced salary ranges. Manual salary
  entry still works; researched salary goes through this separate reviewed application workflow.

### Files, APIs and local setup

Schemas/models/CRUD: `schemas/salary.py`, `models/salary.py`, `crud/salary.py`.
Execution: `tools/tavily_search.py`, `agents/salary_research.py`, `prompts/salary_research.py`,
`services/salary.py`, `services/salary_scoring.py` and the existing worker registry.
UI: `components/salary-research-panel.tsx` on the vacancy Role brief tab.

Prefix: `/staff/vacancies/{vacancy_id}/versions/{version_id}/salary-research`

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/jobs` | Enqueue research; requires CSRF, public-search confirmation and request key. |
| GET | `/jobs` | Authorised history and server configuration availability. |
| GET | `/jobs/{job_id}` | Status, sources, calculations, tool/LLM usage, reviews and warnings. |
| POST | `/jobs/{job_id}/review` | Explicit dismiss/apply with review confirmation and current revision; no review reason required. |

Migration `0024_salary_research` adds `salary_research`, `salary_reviews`,
`research_tool_calls`, and `research_tool_budgets`. All use integer IDs and trailing timestamps.
No existing tables/data are reset. Migrations remain explicit:

```bash
docker compose build backend frontend
docker compose stop backend worker
docker compose up -d --wait postgres
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d backend worker frontend
```

Set `TAVILY_API_KEY` in the shared root `.env` before recreating services; plain restart does not
reload changed Compose environment values. `TAVILY_TIMEOUT_SECONDS=20` bounds each search call.
No live Tavily/Alibaba calls are part of automated validation. A real key/account quota and source
coverage still need a deliberate live acceptance check. The initial implementation may often report
insufficient evidence because searchable snippets do not explicitly establish base pay.


### Complete agent integration: full preparation and retained manual paths

In the vacancy editor, open **Automatic recruitment workflow → Prepare this vacancy automatically**.
Save staff-owned metadata and select optional project documents first. Enter the short brief, choose
optional salary research (with public-search consent and experience/currency), and choose whether
interview questions should be generated after configuration approval. **Start preparation** is an explicit
opt-in; it does not approve content, process historical records, or trigger on each keystroke.
For an existing complete manual brief, uncheck vacancy drafting to start at salary/scorecard preparation.

`POST /staff/vacancies/{vacancy_id}/pipeline-runs/configurations/{configuration_id}/start`
accepts `revision`, `short_brief`, `draft_vacancy`, optional `salary` (the existing ResearchRequest),
`draft_interviews` and `question_count` (1–15). Authentication, assignment and CSRF are required.
Equivalent plan replays reuse the run; concurrent starts are serialized under the vacancy lock.
A different plan cannot duplicate pending configuration-level jobs, including older manual tasks.
Use Postman's **Recruitment workflow / Start preparation** with `version_id`, `revision` and
`allow_pipeline_start=true`. Existing review/apply/approve/publish/save APIs remain the only human gates.

| Component | Automated graph integration | Human boundary |
| --- | --- | --- |
| Vacancy Drafting Agent | `vacancy_draft` route; existing authorised RAG retrieval in the worker | Review/revise and explicitly apply to draft |
| Salary Research Agent and Tavily tool | Optional `salary` route; bounded native LangChain tool calls | Approve then apply, or dismiss; no silent salary write |
| Scorecard Drafting Agent | `scorecard` route after role/salary steps | Apply and approve configuration |
| Clarification Agent | `questions` route after configuration approval | Publish immutable mandatory questionnaire |
| Interview Question Drafting Agent | Optional `interview` job queued alongside `questions` after configuration approval | Review/revise and save question set |
| OCR and Evidence Extraction Agents | Screening extraction stage; OCR only when needed | Unreadable/failed input remains a processing issue |
| Matching and Recommendation Agents | Screening matching/calculation/recommendation stages | Final shortlist/hold/reject remains staff-owned |
| Deterministic Eligibility Agent | Candidate answer submission evaluates confirmations independently | Unknowns remain unresolved; no points or automatic rejection |
| Document indexing and retrieval | Existing background ingestion pipeline and scoped retrieval inside drafting | No historical bulk reindex/research triggered by preparation |

Independent manual vacancy/salary/interview generation now creates an auxiliary checkpointed run;
completion and explicit review actions update its status without silently initiating unrelated work.
Manual revisions within full preparation rejoin the same run. Application-specific interview requests
retain an independent application scope and do not replace the vacancy's role-level interview stage.
Manual APIs/UI remain available when automation is disabled. Already queued historical tasks without
runs are not bulk adopted. Workflow updates refresh the visible proposal/scorecard/question panels.

The existing recruitment tables/JSON state support these routes; this integration adds no migration
beyond the separately added salary migration `0024`. Apply pending migrations explicitly before
restarting backend/worker. Workers must be restarted to load the graph and handler changes.
Changed role revisions block a pending preparation plan; they do not silently apply old proposals.
Use an explicit fresh start for changed inputs, or Resume/retry for an unchanged failed automated stage.
Auxiliary failures use the existing task-generation/revision controls. All provider calls remain in
leased jobs, with bounded retries, one call-accounting row per request, no hidden tracing and no worker
occupied at human waiting states. External calls may repeat after uncertain failures.

Quality Validation and DISC agents are not added here. Mandatory eligibility remains independent;
there is no salary-based candidate scoring, automatic rejection or candidate-facing interview output.

Integration verification (mocked providers only): full backend suite 889 passed / 5 skipped; after
final recovery/gate changes, focused pipeline/vacancy/drafting/salary/scorecard/questionnaire checks
90 passed / 1 skipped. Frontend lint/build and synthetic Chrome checks passed, covering explicit
start, public-search consent, automatic proposal discovery, review navigation and mobile layout.
Compose configuration and one-off backend graph/handler imports passed. Live Alibaba/Tavily calls,
real RAG-model execution and development database migrations were not run by this task.


## External DISC and IQ reports (implemented)

Candidate account sections **02 DISC questionnaire** and **03 IQ Test Result Upload** are active.
DISC is completed only through the built-in 28-group questionnaire; external DISC links and new
report uploads have been retired. Legacy report/media history is retained for authorised review.
IQ continues to offer administrator-managed external links, including the
[Mensa IQ Challenge](https://www.mensa.org/mensa-iq-challenge/#test). Mensa describes its challenge as
practice/entertainment and states it does not qualify users for membership; WeHire does not present
its uploaded score as a verified intelligence measurement.

1. For IQ, the candidate selects an existing application and uploads **1–3 static images per
   submission**. PDF is not accepted for assessment screenshots. PNG/JPEG/WebP only, maximum 5 MiB
   per image, 16 megapixels and 8000 pixels on either side. Filename extension must match decoded
   content. Animation, malformed images and decompression bombs are rejected. Next's proxy permits
   16 MB so three images plus multipart overhead reach the backend. Resume upload remains independent.
2. Original image bytes are stored unchanged in PostgreSQL BYTEA, separate from metadata, under
   integer identifiers. Candidate filenames remain metadata; there is no filesystem path derived
   from filenames and no public file URL. Versions and earlier submissions are retained. Upload
   retries use scoped idempotency keys and exact original bytes/filenames, without resume hashes.
3. An assigned active HR/hiring-manager account owns the automatic interpretation job. If no such
   account exists, uploads are retained as `awaiting_staff`; assigned staff can enqueue interpretation
   later. No provider calls occur in the multipart request. Model calls use the existing configured
   Alibaba/LangChain adapter; its deployment must support images. Unsupported vision fails explicitly.
4. Vision OCR produces bounded transcriptions, reported fields and image-number/quotation references.
   The DISC or IQ Interpretation Agent then receives only this reported result context, not resumes,
   vacancies, eligibility or scores. Invalid references/quotes are rejected against the OCR text.
   This validates transcription consistency, not the original test's authenticity or semantic accuracy.
   Unreadable/wrong-type reports remain labelled accordingly; missing values are never invented.
5. Explanations contain **2–5 short sentences**, with separate literal highlights rendered as React
   `<strong>` elements. Raw model HTML/Markdown is not rendered. Reported fields and limitations are
   collapsible. Candidate interfaces show their own images and processing/readability state; staff
   see explanations, extracted reported fields and interpretation history.
6. Staff resume review includes the separate assessment panels. Administrator **Applications** adds
   **View resume · DISC · IQ** inside each row/card; expanding it groups resume downloads, original
   screenshots, concise explanations and version/history controls. Global, server-side AI-recommendation
   and decision filters apply before pagination and work together. Recommendation freshness uses only
   screening, resume and eligibility records; assessment records are deliberately absent.

**Separation:** the built-in DISC questionnaire and IQ upload are required and candidate-supplied. Neither changes
eligibility, screening points, recommendations, ranking, routing or salary. No test questions are
generated, sites scraped, test answers submitted, intelligence/personality inferred beyond the
reported content, or hiring actions recommended from these assessments. Definitions/scales remain
provider-specific; no percentile conversion, diagnosis or candidate ability prediction is generated.
An application’s checklist remains incomplete until its resume, built-in DISC response and IQ screenshots are received (1–3 IQ images). Resume screening still starts independently; assessment values and interpretation failures never change screening outcomes or upload completeness. Existing applications show missing uploads without automatic historical processing.

**Persistence:** migration `0025_assessment_results` adds `assessment_submissions`, `assessment_images`,
`assessment_image_contents`, `assessment_extractions` and `assessment_interpretations`. Originals,
reported extraction and interpretation are separate, with PostgreSQL append-only guards and trailing
created/updated/deleted timestamps. Archive of an application revokes normal candidate/staff access;
administrator retention review remains explicit. There are no assessment deletion endpoints.

**Execution:** the existing worker handles `assessment.interpret` with leases, bounded worker retries,
actual token accounting and atomic extraction/interpretation/result/audit completion. An independent
LangGraph assessment run records progress, including when recruitment automation is disabled; it has
no edge into the screening graph. Existing screening automation remains unchanged. Every outbound OCR
or explanation request has its own llm_calls row; raw screenshots, prompts and responses are
excluded from logs. Independent retries may repeat uncertain external calls. Failed re-interpretation
retains earlier saved interpretations in history. The latest 100 submissions/30 jobs per submission
are shown; original stored history is retained.

**APIs:**
- `GET /applications/{application_id}/assessments`: own submission history, links, limits and status.
- `POST /applications/{application_id}/assessments/{disc|iq}`: multipart `provider` and repeated `files`
  (1–3), authenticated candidate, CSRF and `Idempotency-Key` required.
- `GET /applications/{application_id}/assessments/{submission_id}/images/{image_id}`: own original.
- Staff equivalents under `/staff/applications/{application_id}/assessments` expose reported results;
  `POST /{submission_id}/interpret` explicitly queues/reuses a job for assigned staff with CSRF/key.
- Administrator-only counterparts under `/admin/applications/{application_id}/assessments` support
  retention review and original-image access; resume downloads are available through the admin-scoped
  `/admin/applications/{application_id}/resumes/{document_id}/download` route.
- `GET /admin/applications?recommendation=...&decision=...` applies combined filters globally. The table also shows the latest current
  stored screening score after Status (and on mobile cards). Complete results display `/ 100`;
  historical partial results retain earned points and coverage; pending, failed or superseded
  results display Awaiting assessment. `configuration_id` filters the pinned vacancy scorecard;
  `score_order=desc|asc` requires that filter and sorts numeric complete totals before pagination,
  with missing/partial totals last and application ID as the stable tie-breaker. The All vacancies default is
  application order; selecting a vacancy/scorecard defaults the UI to highest score first. `score_scopes` supplies the available vacancy/configuration filter options.
  Eligibility, DISC/IQ, AI categories and staff decisions do not change these scores.

All originals are served with authenticated scope, `no-store`, detected image MIME and `nosniff`.
Image decoding is structural validation, not antivirus/malware scanning. Model previews remove metadata
and are resized; the stored originals are untouched. No new model keys or dependencies are required
(Pillow already exists). Do not assume live deployment vision compatibility from mocked tests.

Apply explicitly, preserving existing database volumes:

```bash
docker compose build backend frontend
docker compose stop backend worker
docker compose up -d --wait postgres
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d backend worker frontend
```

Assessment validation: full backend regression suite 911 passed / 5 skipped on an isolated
PostgreSQL/pgvector database; final assessment/migration checks 20 passed. Frontend lint/build and
synthetic Chrome checks passed for provider links, the three-image limit, CSRF upload, IQ page,
bold explanations, screenshot/resume review, combined filters and mobile layout. Postman scripts
parse successfully. Live provider acceptance and genuine assessment interpretation quality remain
unverified; no paid model calls, real candidate processing or development migrations were run.

### Required application upload checklist

After resume upload, candidates see links to the required DISC and IQ uploads for that exact
application. Both assessment pages retain the application selection and show received/missing
files after submission and on revisits. `completion` is derived server-side from active resume
and assessment records: `{complete, received: {resume, disc, iq}, missing}`. It is included in
resume list/upload and assessment list/upload responses; assessment lists expose `required: true`.
This is file-submission completeness, not a hiring outcome or a claim that an uploaded report
is verified. AI processing may fail without undoing receipt. Staff/admin assessment panels show
the same checklist. No migration is needed for this policy change; the pending assessment
migration remains required for installations that have not applied it.

Salary research output now includes `interpretation.proposal` with `status`, `minimum`, `maximum`,
`currency`, `period`, `source_ids` and `rationale`. `calculation.minimum/maximum` contain the validated
AI proposal used by existing review/apply APIs; `calculation.benchmark` and `benchmark_comparison`
are informational only. Comparability and synthesis remain model judgements requiring staff review.
No database migration or environment change is required; research remains an explicit optional workflow stage.

Assessment status clarification: `completion.complete` describes upload receipt only.
`completion.processing.disc/iq` reports the latest submission’s latest job as not_uploaded,
awaiting_staff, queued, running, failed, succeeded or needs_review. Only readable extraction plus
a saved interpretation is labelled interpretation complete. Failed/partial/unreadable/wrong-type
reports remain visible as needing attention; the candidate checklist polls for transitions and
never labels file receipt as “Application complete”. No assessment values change screening scores.

Salary evidence semantics: the LLM classifies compensation basis, comparability, currency and
pay-period meaning from the full supplied title/excerpt, with reasoning and explicit uncertainty.
Backend keyword/regex dictionaries for those meanings have been removed. Backend checks still
enforce source IDs, matching quotations/amounts, positive ordered ranges and requested proposal
currency/period. Structured total/unknown basis, unknown period, non-comparable samples and
other currencies remain excluded by policy. Historical results are not recalculated automatically.

Salary research no longer asks for an internal salary band. New research snapshots derive their
comparison limits from the saved vacancy configuration’s `salary_min`/`salary_max`, only with
matching currency and pay period. These values stay out of Tavily queries and model messages.
New research request bodies must omit `internal_min`/`internal_max`; old job snapshots/results
remain readable and only those retired fields are ignored when resuming historical preparation
plans. Approval and Apply remain explicit; applying replaces the draft salary with the AI proposal.
The legacy snapshot field names and `internal_band_conflict` response key remain for stored-data
compatibility; they represent the frozen saved-role reference for new research. No migration needed.


Interview drafting also runs automatically for manually created vacancies when recruitment automation
is enabled. Vacancy approval queues mandatory-question and interview-question generation in the same
transaction; neither waits for the other's generation or human review. With two worker processes,
the provider calls can run concurrently. Each job retains its own lease, request accounting and retry
history. Staff can publish the mandatory questionnaire and save the interview set in either order;
the preparation run becomes ready only after both required review gates are complete. Configurations
with no mandatory rules queue interviews directly. Staff still review and save the generated interview set. Explicit preparation plans with `draft_interviews=false` retain
that opt-out. Existing historical vacancies are not bulk processed.


Screening decisions accept an optional `remark` (up to 4,000 characters); an omitted/blank remark
is stored as null. Apply explicit migration **0026_optional_decision_remark** before running the
updated backend. Existing decision reasons are preserved as remarks; confirmation, permissions,
input freshness and append-only history still apply. Recommendation summaries now request short
explanations with bold key phrases; existing saved recommendations are not regenerated.


The assistant's LLM accounting agent is named `staff_assistant`. Apply explicit migration
**0028_staff_assistant_agent_name** before running the updated backend: it renames existing
`hr_assistant` rows in `llm_calls` (the append-only guard is suspended only for that rename and
restored in the same transaction) and updates the configuration-scope check constraint.


Screening quality validation adds the `resume.validate` task, the `quality_validation` agent and
the append-only `screening_validations` table. Apply explicit migration **0029_quality_validation**
before running the updated backend. The screening pipeline now runs extract → match → recommend →
validate. Code checks configuration/resume/eligibility drift first (critical drift skips the model).
The agent then compares candidate answers with resume evidence (experience, education, CGPA,
certifications and other stated details; about half the required experience is accepted) and checks
ratings and the recommendation for unsupported claims. Critical rating or recommendation issues
trigger one automatic rerun of that stage with the validator's notes; anything still critical is
left for manual review. Critical answer contradictions put the application in Requirement check.
Staff can also queue a check with `POST /staff/applications/{id}/quality-jobs`
(`{"recommendation_id": n}`, `Idempotency-Key` header); manual checks never rerun automatically.
Matching now rates every criterion 0-4 (missing evidence is 0).


Staff assistant validation diagnostics are saved per call in `llm_calls.validation_errors`
and returned by the owned assistant job-status endpoint. The chat's **Response validation details**
shows attempt/call, safe error codes and field paths (for example `kind: missing` or
`reference_ids.0: assistant_unknown_reference`). Invalid output fails immediately with these diagnostics; no automatic correction request is sent. Raw output, rejected field values and arbitrary field names
are excluded. Older calls with NULL diagnostics cannot be reconstructed; submit a new question
after updating the worker to obtain detailed diagnostics. Historical records can contain repair calls; job status remains authoritative. No new migration is required.


Staff assistant answers now use the native LangChain `submit_staff_answer` output tool,
with required `kind`, `answer` and `reference_ids` fields. The tool is an output contract,
not a recruitment action, and never executes a database operation. Provider requests require
native tool calls; ordinary prose/Markdown final answers are not saved. The last model round
is reserved for the answer contract. Schema and citation checks, single-attempt validation and per-request
usage logging remain active. This avoids parsing free-form answer text as JSON; malformed
native arguments or unsupported provider behaviour can still fail safely. Automated checks use
mocked HTTP/native responses; no live paid provider acceptance check was performed.


### Single-attempt AI output validation

Automatic output-repair prompts and calls have been removed from every AI task, including the
staff assistant. Invalid JSON, schema violations, unsupported citations or invalid native tool
arguments fail the request immediately. Safe diagnostics and actual token usage are retained;
invalid output is never silently saved or approved. Temporary provider/network failures still use
bounded worker retries. Staff-requested revisions remain explicit actions.

A stage can legitimately require multiple requests: OCR per page, assessment transcription then
interpretation, salary tool selection then interpretation, and valid staff-assistant tool rounds.
These are required processing steps, not output repairs. The Quality Validation Agent's one
workflow-level corrective rerun and `quality_feedback` remain separate and unchanged.

`SCORECARD_REPAIR_ATTEMPTS` has been removed from settings, Compose and environment examples.
Old queued snapshots may contain `repair_attempts`; readers discard only that retired control
without emitting or executing it. Other unexpected fields remain rejected. Historical call rows
and token totals are preserved, including their old repair labels. No database migration is needed.
After updating, run `docker compose up -d --force-recreate backend worker frontend` to reload settings
and UI. Automated verification uses mocked providers; no live paid calls are required.


### Step 20 — integrated workflow verification

See [workflow verification and recovery](docs/workflow-verification.md) for the coverage matrix,
repeatable isolated-database runner, runtime commands and remaining acceptance checks. From
`backend/`, run `uv run --locked python -m scripts.verify_workflow` for the full mocked Docker/
PostgreSQL/pgvector suite, or add `--suite pipeline` for the connected workflow/recovery checks.
Each execution creates a new test database and retains it; existing databases and volumes are
never reset or removed. The fixtures apply/check migrations themselves.


### Apply a vacancy proposal without saving the form first

Vacancy drafting accepts the current role form as optional `brief` input. Generation freezes it in
the job snapshot without saving the role. A successful vacancy job's status includes `rendered`
(`title`, `jd`, `responsibilities`): the exact role-brief wording the proposal fills in. The UI places
it in the form; **Save role brief** then calls the apply endpoint with the whole form as `brief`
alongside `revision` and `review_confirmed: true`. With `brief`, the form is saved exactly as sent
(staff edits to the AI wording are kept) and every required field must be filled (422 otherwise).
If the proposal went stale after it was placed in the form, the form is saved as an ordinary role-brief
save and the proposal is not recorded as applied. Requests omitting `brief` keep the original
snapshot-based behaviour: snapshot settings plus the AI wording, refused when stale.
Permissions, source/configuration freshness and explicit vacancy approval still apply. Interview
question generation continues to use the saved approved configuration only.


The default two workers also run approved-question jobs in parallel (one task per process):

```bash
docker compose up -d --build backend worker frontend
```

This changes worker capacity; it does not regenerate historical vacancies or auto-publish question sets.
No schema migration is required for parallel question scheduling. Approval replays reuse existing branch
jobs. Explicit retry of one failed branch retains its sibling's job and saved result.


Staff assistant file cards: `get_application_attachments(application_id, kind="all", include_history=false,
limit=10, offset=0)` is a native read-only tool. It lists metadata for the latest resume and **all
images** in the latest DISC/IQ submissions (up to three each). Select `kind` to show one type;
`include_history=true` includes earlier resume/assessment versions. Results include total, has_more
and next_offset; the assistant can fetch subsequent pages within its existing tool/context budget.
Every returned attachment is added to chat cards, even if the model cites only one. No automatic
model calls or historical processing are triggered by viewing files.

Examples: “Show all DISC images for application 15”, “Show the resume and IQ screenshots for
application 15”, or “Show earlier resume versions for application 15”. Image cards offer enlarged
previews and downloads; PDF cards offer a browser-dependent inline viewer and download fallback;
DOCX cards download the original. Failed loads show a safe error and can be retried.

Only canonical references are persisted in the existing assistant-message references JSON; message
history and owned job-status responses expose a separate `attachments` array. No migration is
needed. File bytes and file URLs are not sent to the chat model. History, completion and file opens
recheck assigned-staff permissions. Browser file actions use authenticated no-store APIs and short-lived
blob URLs; originals have no public links. Existing assessment/resume APIs enforce access again.
No changes to screening, DISC/IQ interpretation, recommendations or recruitment decisions.


Unexpected worker failures now log a bounded JSON diagnostic with `job_id`, `task_type`, `attempt`,
a safe `exception_type`, and application-relative `file` / `function` / `line` frames. Known static
salary provenance errors also receive a safe `reason_code`; database errors include standard SQLSTATE
when available. Inspect these using `docker compose logs --tail 200 worker` or follow with `-f`.
No exception text, source lines, locals, SQL statements/parameters, credentials, uploaded content,
model responses or lease tokens are logged. Unknown custom exception names are masked. Existing
`execution_failed` API/database codes, retry limits and atomic result persistence are unchanged;
no migration is needed. Diagnostics cover future failures after worker restart; previous exceptions
cannot be reconstructed from the generic database code. Do not rerun paid jobs automatically to
obtain diagnostics; reproduce using mocks first or retry deliberately through existing controls.


## Candidate Discovery Part 1: historical evidence retrieval

Part 1 is the retrieval foundation. Part 2 below adds a separate provisional evaluation workflow and
staff UI; it does not change Part 1 indexing or execute historical backfill automatically.
Successful resume evidence extraction atomically queues a separate `candidate.index` job. This job uses
the existing worker leases, retry limits and result fencing, without advancing the screening graph.
Index failures do not block the matching/recommendation path. Existing documents and project RAG remain separate.

`candidate_evidence_indexes` and `candidate_evidence_chunks` retain immutable profile-bound professional
fact windows and vectors. Provenance resolves through extraction → document/version → application → candidate,
with fact and source IDs on every chunk. Only allowlisted skills, job titles/work descriptions,
project names/descriptions/technologies and education qualifications/fields are indexed. Raw resume
paragraphs, citation quotations, filenames, contact fields, employer/institution identity, dates and
DISC/IQ records are not embedding inputs. Email/URL/telephone and labelled sensitive clauses are redacted
from free text defensively; this is not a general-purpose PII classifier. Existing extraction quality still
matters, so use reviewed synthetic fixtures when assessing privacy and retrieval quality.

Staff need **both the target vacancy assignment and source vacancy assignments**; administrator status
alone does not expand access. Inactive candidates, archived/deleted vacancies/applications/assignments,
old resume versions and old extractions are excluded in the scoped SQL query before similarity filtering
and limiting. People already applying to the target vacancy are excluded. Results are grouped by candidate,
with duplicate text removed across applications/versions. Access/current source inputs are checked again
around model calls; changes fail closed. No original files are read during retrieval.

The approved configuration's role title, seniority, JD, responsibilities and criteria form a bounded query
(maximum 512 `cl100k_base` tokens; response reports `query_truncated`). Professional facts use Unicode-safe
256-token windows with 32-token overlap, at most 800 windows per extraction. Embeddings are batched at 32.
Exact pgvector cosine search retrieves up to `CANDIDATE_RETRIEVAL_TOP_K` chunks (default 100), with
`CANDIDATE_CHUNKS_PER_PERSON` (default 3, maximum 5) applied **before the global limit**. Up to
`CANDIDATE_RERANK_POOL` (default 30, maximum 50) distinct evidence bundles are ranked by the existing Qwen
reranker, then at most **10 distinct people** are returned. No Alibaba/chat-model evaluation occurs here.
The adapter returns an order only; `CANDIDATE_MIN_SIMILARITY` (default 0.35) gates vector relevance.
This threshold is configurable and uncalibrated: it is **not suitability, confidence or a hiring score**.
Fewer results, including zero, are valid. Part 2 evaluates at most the 5 highest-ranked people from this shortlist.

Embedding provider/model/dimensions and professional-window profile must match exactly. Changes require
explicit reindexing/backfill; old vectors are retained and never searched under a different profile.
Mixed dimensions are guarded before cosine evaluation. There is no fixed-dimension ANN index yet;
exact search preserves scoped recall but should be load-tested on the intended corpus before scaling.
The root `.env` supplies existing `EMBEDDING_*`, `RERANK_*` and `LOCAL_MODEL_*` settings; the reranker is
required for candidate preview even if project RAG's `RAG_RERANK_ENABLED` is false. No new secrets/env file.
Missing embedding configuration produces an `awaiting_configuration` job result and publishes no vectors.

APIs (authenticated assigned HR/hiring manager):

- `POST /staff/vacancies/{vacancy_id}/candidate-discovery/retrieval-preview`:
  `{"configuration_id": 123, "limit": 10}`; approved configuration required, limit 1–10.
- `POST /staff/candidate-evidence/{extraction_id}/index-jobs`: explicit reindex, `Idempotency-Key` required;
  returns `202` with job ID/status/replay flag. Use a fresh key for an intentional retry/new profile.
- `GET /staff/jobs/{job_id}`: existing scoped polling; result contains extraction ID/status only, not vectors/text.

Both POSTs require `Origin` and `X-CSRF-Token`. Requests cannot supply staff identity, candidate pools,
embedding models, SQL or free-form retrieval queries. Preview returns candidate IDs and evidence references
(application, document/version, extraction, fact, source, chunk); no scores/categories. Model-call accounting
reuses `library_model_calls` with `candidate_index` / `candidate_query` purpose and real reported embedding
usage (NULL when absent), without prompts/text. Qwen reranking returns no token usage. Audit events retain IDs only.
Use the **Candidate Discovery Part 1** Postman folder; `allow_candidate_discovery=true` opts in, CSRF and
index request keys are generated automatically, and `candidate_discovery_job_id` is retained for polling.

Apply the forward migration, then start/recreate the backend and worker from the repository root:

```sh
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d --build backend worker
```

Historical backfill is **explicit, queue-only and page-bounded**. It never extracts old files or calls a
model in the CLI. It scans only current successful professional evidence accessible to the selected active
staff identity. From `backend/`, after reviewing the real staff ID:

```sh
uv run --locked python -m scripts.backfill_candidate_evidence --staff-id 123 --limit 100 --run-key initial
# Resume using the returned next_after (example cursor only):
uv run --locked python -m scripts.backfill_candidate_evidence --staff-id 123 --after 456 --limit 100 --run-key initial
```

Repeat the same page/run key safely after interruption. Advance the cursor only after a committed response;
`more_possible=false` ends the scan. Inspect queued jobs separately. Configure embeddings first; a changed
profile automatically changes the backfill idempotency signature. Use an intentional new `--run-key` to
retry completed/failed work under the same profile. Backfill does not broaden source permissions or run on startup.

Tests: `tests/test_candidate_discovery.py` uses mocked embeddings/reranking with actual PostgreSQL/pgvector,
checking extraction queueing, current versions/extractions, profiles/dimensions, grouping/caps, fewer/zero
matches, reranker validation, source revocation, candidate isolation, CSRF, rollback/retries and accounting.
Provide `TEST_DATABASE_URL` pointing to a **new empty disposable PostgreSQL database**; the shared fixture
migrates it and checks schema drift. Never reuse/reset an existing database. No live paid/model calls are needed.


## Candidate Discovery Part 2: provisional historical talent recommendations

Administration → Vacancies → vacancy detail now has **Potential candidates**, beside Preview,
Mandatory questions and Interview questions. It reads saved discovery history; mounting/reloading the page
never starts generation. Approving a vacancy never starts a search: staff start one with **Find matches** /
**Refresh matches** on Candidates (matched to a vacancy) or the assistant's card, which queues retrieval and
fresh evaluation.
The new workflow is independent of mandatory/interview questions, existing application screening and DISC/IQ.
It shares worker capacity and the configured local Qwen/model services, so it adds workload.

`CANDIDATE_DISCOVERY_ENABLED=true` (default) enables staff-started searches.
Set it to `false` in the existing root `.env` and recreate backend/workers to disable Part 2 generation
for a demonstration; queued discovery jobs stop without model calls, and saved history can still be read. This does not disable Part 1 evidence indexing.
Existing LLM/provider keys and Part 1 retrieval limits are reused; no additional credentials.

The independent LangGraph has inspect → retrieve / evaluate / finish / wait transitions. Graph nodes
perform short database transitions only. `candidate_discovery_runs` persists the frozen approved role,
scorecard, model settings, thresholds, phase and retrieval job; `candidate_discovery_results` persists
one frozen professional snapshot and one evaluation job per distinct person. The backend and Pydantic
contracts enforce **at most 5 distinct candidates per run**, including before evaluation dispatch.
A retrieval job calls Part 1, including its source assignments, filters and grouped Qwen reranking, requesting
the 5 highest-ranked people. For each person it freezes the newest document/extraction among that person's
returned evidence references, together with the approved target scorecard. No application is created.
Sources use allowlisted professional facts and their sanitised, source-validated quotations only,
without assessment tables, original file bytes, mandatory answers or previous hiring outcomes.

Each candidate job invokes the shared matching agent once with discovery-specific prompt guidance,
validates all criterion IDs and citations against the frozen snapshot, and reuses `scoring.calculate`
with Decimal arithmetic. It never writes `screening_results`, existing recommendations or human decisions.
The backend maps provisional earned points to transparent discovery categories:

| Provisional points | Discovery category |
| --- | --- |
| 75.00–100.00 | Strong potential |
| 50.00–74.99 | Potential fit |
| Below 50.00 | Limited fit |

Partial/legacy calculations, when present, keep their assessed/unresolved weights and are not promoted
to Strong potential without a complete total. New matching output assesses each criterion 0–4; a zero
for absent supporting evidence describes a resume gap, not proven inability. All labels/scores remain
**provisional**: interest, availability and eligibility for the new role are **unconfirmed**. DISC/IQ
cannot influence these scores/categories. Concise explanations and evidence gaps reuse the model's
validated criterion explanations, with safe bold emphasis; category/score arithmetic is backend-owned.
Failed or unavailable evaluations retain no category or score and are shown separately from Limited fit.

Runs are private to their requesting staff member. Both target assignment and the source vacancy
assignments are required, including for administrators viewing the broader vacancy overview. Other
assigned staff can request their own scoped run. One active run per configuration is enforced under the
vacancy lock and by a partial unique index; conflicting refreshes return 409. Approval runs additionally
have a unique configuration constraint. Refresh keys replay the same run without model work.
History is paginated (20 runs/page, `before_id` cursor). Source access is rechecked before generation,
at completion and on each read; file previews/downloads recheck normal source permissions again.
Removed source access hides those results. New approved target versions, changed scorecards, and newer
resumes/extractions flag saved results as stale; they are excluded from fresh ranking. Evaluation of
changed/unavailable inputs is withheld. Old snapshots/results remain retained for history.

The page shows progress, run history, category filters, Decimal scores descending among fresh successful
results, coverage/unresolved weight, gaps, criterion ratings/citations and authenticated resume cards.
Failures/unavailable/stale results are distinct. Motion honours reduced-motion preference; model text
is escaped and supports bold only, never raw HTML/model-supplied URLs. No outreach, contact workflow,
automatic applications, eligibility decisions or hiring decisions are added.

APIs (staff session; no administrator bypass):

- `POST /staff/vacancies/{vacancy_id}/discovery-runs`, body `{"configuration_id": 123}`,
  with CSRF, Origin and `Idempotency-Key`: queue explicit refresh; returns 202 and run ID.
- `GET /staff/vacancies/{vacancy_id}/discovery-runs?configuration_id=123&before_id=456`:
  saved owner-private run history; `before_id` optional.
- `GET /staff/vacancies/{vacancy_id}/discovery-runs/{run_id}?category=potential_fit`:
  saved progress/results; category optional (`strong_potential`, `potential_fit`, `limited_fit`).
- Existing `/staff/jobs/{job_id}` exposes scoped job/accounting status; discovery job status is owner-private.

Migration/startup, from repository root (no backfill command is needed for Part 2):

```sh
docker compose run --rm --no-deps backend uv run --locked alembic upgrade head
docker compose up -d --build backend worker frontend
```

Forward migration `0033_candidate_discovery_runs` creates new tables/guards only; no historical jobs or
applications are inserted. Workers use existing leases, recovery and bounded retry settings. Successful
candidate results are retained across another candidate's retry; failed candidates are not retried by
page reload. Every actual model request has its own `llm_calls` row (`candidate_discovery` agent) and
provider-reported usage; Part 1 query embeddings use existing reference-only model accounting. No hidden
provider retries, repair calls, prompt/schema tracking or external tracing. Completion, result storage
and graph advancement are one fenced transaction. Terminal job failures/recovery advance discovery
so active-run slots do not remain stuck.

The **Candidate Discovery Part 2** Postman folder has saved history/detail and opt-in refresh requests,
automatic CSRF/request keys, and `discovery_run_id` capture. Set `allow_candidate_discovery=true`
after reviewing the approved configuration. Reloading or GETs never make model requests.

Verification uses `tests/test_discovery.py` with synthetic Qwen and chat responses in new isolated
PostgreSQL/pgvector databases, including migrations/schema drift, approval/refresh triggers, concurrency,
5-person bounds, Decimal categories, no application/screening writes, permissions, CSRF, stale inputs,
crash rollback/retries, actual call accounting, and citation/provenance validation. For focused tests:

```sh
# backend/, TEST_DATABASE_URL must point to a NEW empty disposable database
CANDIDATE_DISCOVERY_ENABLED=false uv run --locked python -m pytest tests/test_discovery.py -q
# frontend/
npm run lint
npm run build
```

The discovery tests explicitly enable the feature where needed; general workflow verification disables
automatic discovery to keep older fixtures isolated from extra jobs. The verification runner clears both
current and legacy LLM keys. Do not reuse/reset existing test or application databases. Local Qwen
retrieval quality, the Part 1 similarity threshold and category thresholds still need review on your
representative corpus; mocked checks do not establish live provider behaviour or recommendation quality.

New discovery runs freeze `candidate_limit=5`; the UI displays that saved budget. Older ten-person
run history is retained and continues to show its original limit. The database's original ten-slot
constraint is retained for historical rows; backend dispatch, evaluation and retrieval-output validation
now enforce five. No migration, reindexing or environment change is needed for this budget reduction.
Part 1 may still retrieve/rerank a broader local-Qwen pool; only its top five enter paid evaluation.

## Built-in DISC questionnaire (responses only)

The candidate DISC page now offers the project-owner-supplied 28 groups of four statements.
Each group requires exactly one **most like me** and one **different least like me** selection;
all 28 groups must be complete. Green/red thumb buttons are keyboard accessible and the page
shows completion progress. Unsubmitted choices remain in memory only; leaving/reloading loses them.
External DISC links and new report uploads are retired; only the built-in questionnaire is offered.

**No scoring key was supplied.** Completed questionnaires save answers and show `scoring_status:
not_configured`, `scores: null`. No D/I/S/C factors, percentages, styles, AI interpretations or
validated-profile claims are generated. This was explicitly selected as the current scope.
The saved questionnaire snapshot preserves the wording and group/statement positions (zero-based
statement indexes). Staff/admin assessment views can inspect the candidate's selected responses.
`awaiting_scoring` means answers were received, not that interpretation succeeded; the submission
acknowledgement requiring successful interpretations is not shown for this state.

The first built-in DISC response locks the application's questionnaire item. Missing resume, IQ or
mandatory answers stay independent. Original-key exact retries are safe; changed answers, new-key
retakes, ownership injection and incomplete/duplicate groups are rejected. The submission holds the
existing vacancy/application locks, and built-in rows are unique per application. Archived built-in
responses cannot reopen submission. Historical external DISC reports remain available but neither
satisfy completion nor block a first built-in response. New attempts after the six-month cooldown
receive their own response slot. DISC stays outside screening, eligibility, candidate ranking and
recommendations. The scoring and optional commentary extension is described below.

API (authenticated candidate; POST also requires CSRF and Idempotency-Key):

- `GET /applications/{application_id}/disc-questionnaire`
- `POST /applications/{application_id}/disc-questionnaire/submissions`

Existing candidate/staff/admin assessment endpoints expose a separate `builtin_disc` response;
existing ownership/assignment/admin scope checks apply. No public file URLs are created.

Apply the forward migration before using the updated backend:

```bash
# Repository root, existing Compose services:
docker compose exec backend uv run --locked alembic upgrade head
# Or from backend/ locally:
uv run --locked alembic upgrade head
```

Migration `0035_builtin_disc` adds `builtin_disc_submissions` without rewriting prior records;
downgrade refuses to discard submitted responses. No environment changes or backfill is needed.
Focused checks: `uv run --locked pytest tests/test_disc_questionnaire.py tests/test_application_policy.py tests/test_assessments_api.py -q`.
PostgreSQL cases require a **new empty disposable** `TEST_DATABASE_URL`, following the existing
safe test instructions. No existing database should be reset.

## Custom WeHire DISC scores and AI reflection

This supersedes the response-only/scoring-not-configured scope described above. The current
questionnaire is `wehire-disc-3`, scored with method `wehire-disc-classic-v1`. Its 112 statements
were written by WeHire from a classic most/least DISC word list (one sentence per word). The key is in
`backend/app/data/disc_mapping.json`, and the readable review (word, Most, Least, statement) is
`backend/app/data/disc_mapping.md`. It is not a validated assessment, and no keys are generated per
candidate. Candidates see the sentences only, never the source words or factors.

Every statement has its own **Most** factor and **Least** factor, which can differ; `N` means the
choice is not scored in that column (for example "Good natured" is S/N and "Calm" is N/S). Groups
therefore do not offer each factor once: the scorable statements are Most D 27, I 28, S 26, C 24
(N 7) and Least D 27, I 26, S 27, C 26 (N 6). A candidate picks one Most and a different Least in
each group.

```text
Graph 1 (Most)       = Most picks per factor
Graph 2 (Least)      = Least picks per factor
Graph 3 (Difference) = Most - Least per factor (N is never computed)
position = linear interpolation in the factor's norm table (0 = chart floor, 7 = top)
level    = ceil(position), clamped to 1-7; level 4 is the midline band
```

The norm tables are embedded in the key (`norms`) and are **provisional**. They were read from the
classic paper scoring charts: a value printed on a segment line sits in the band below it, Most D of
0 (not printed) sits at the chart floor, and values between printed numbers are interpolated. They
correct for factors being picked at different rates: a Most-minus-Least of 0 is level 6 for D but
level 3 for S. Replace them with WeHire's own norms once enough candidates have answered.

Scores carry `counts`, `graphs` (raw, position and level per factor for each graph), `factors`
(most, least, net and Graph 3 level), `high_factors` (Graph 3 above the midline) and exact
`rank_groups` by Graph 3 position, which drive the commentary's allowed factors. The UI shows the
Overall graph with the midline band, the Most and Least graphs, a level per factor and the raw
counts. Levels are **not percentiles, probabilities, intelligence, abilities or evidence of job
suitability**.

Only the current questionnaire is scored. Earlier versions (`wehire-disc-1`, `wehire-disc-2`) and
their keys are removed; their submissions keep the scores stored in their `builtin_disc_reports`
rows, which the UI still shows as the earlier percentage pie. An unfinished draft from an earlier
version is not restored; the candidate starts the current set.

New completed questionnaires immediately persist a separate `builtin_disc_reports` score record
with its mapping snapshot; submitted answers are never rewritten. If the shared `LLM_MODEL` and
Alibaba credentials are configured, submission also queues `disc.explain`. Scores remain available
when commentary is queued, fails or cannot be configured. Legacy response-only records receive a
read-only calculated score preview; loading/reloading **never** starts paid work. The candidate
can explicitly generate commentary for an older response or retry a failed commentary job using:

`POST /applications/{application_id}/disc-questionnaire/report-jobs`

This endpoint requires candidate ownership, active application context, CSRF and Idempotency-Key;
extra body fields are rejected. Concurrent requests reuse active work. Jobs are owned by the same
candidate and use the existing leases, scope revocation, capped whole-job retries (at most two
attempts) and atomic completion. There are no automatic repair calls or hidden SDK retries.

`app/prompts/disc_profile.py` and `app/agents/disc_profile.py` use **one accounted provider call per
attempt**. Only backend-calculated factor counts/shares/rank ties are supplied—no names, contact
details, resume, vacancy, eligibility answers or recruitment results. The output schema contains
reflection prose, work-preference statements, illustrative activities/role examples and reflection
questions; it cannot replace scores. It must not infer qualifications, expertise or job suitability.
Role examples are personal exploration ideas, not actual vacancies, adverts, hiring recommendations
or employer matches. No job search is performed. Numeric percentages and links in generated prose
are rejected. Raw prompts/responses are not added to accounting logs; actual provider token usage
is recorded as agent `disc_profile`. Existing candidate/staff/admin permission boundaries remain.
DISC data never enters the recruitment graph, candidate ranking, eligibility or matching scores.

Apply forward migration `0036_builtin_disc_reports` before starting the updated backend/workers:

```bash
# Repository root with Compose running:
docker compose exec backend uv run --locked alembic upgrade head
# Local alternative from backend/:
uv run --locked alembic upgrade head
```

No environment changes, historical backfill, or database reset is needed. Scores for older responses
are available without a paid regeneration; commentary is generated only through explicit submission
or the candidate's generation button. Downgrade refuses to discard persisted reports. Run focused
mocked checks with `uv run --locked pytest tests/test_disc_profiles.py tests/test_disc_questionnaire.py -q`;
PostgreSQL cases require a **new empty** disposable `TEST_DATABASE_URL` per the safe test instructions.

DISC commentary generation receives an explicit backend `allowed_factors` list. Its per-result
JSON schema restricts career factor labels to that list, uses `uniqueItems:true`, and bounds the
array length to the allowed factor count. Prompt and post-generation validation use the same
leading-rank/tie policy. `llm_calls.validation_errors` distinguishes `disc_factor_not_allowed`
from `disc_duplicate_factor`, with safe paths such as `career_exploration[0].factors[1]`; rejected
values and generated text are not logged. Older generic diagnostics are not rewritten. This change
adds no repair calls, migrations, provider retries or score changes.

### Built-in DISC only

Candidates now complete DISC only through the 28-group WeHire questionnaire. External DISC test links and report uploads are retired (the multipart DISC upload route rejects new requests). The external test catalogue and its administration accept IQ links only. Historical DISC reports and images remain available through existing authorised history/media APIs, but do not satisfy DISC completion or prevent a first built-in questionnaire response. IQ uploads and links are unchanged. No new migration or environment setting is required for this retirement.

### Parallel salary research and scorecard generation

Manual salary research has its own durable auxiliary run and can run alongside scorecard
preparation for the same saved draft. Separate progress appears in each panel; returning to a
tab loads the saved job without generating again. Duplicate active requests are rejected under
the vacancy lock, while retries with the original idempotency key return the original job.
Explicit preparation plans retain their automatic stage ordering and review gates; manual
parallel requests do not replace their current stage.

Salary freshness compares title, seniority, location, employment type, work mode, saved minimum
experience (new research), and the compatible saved salary reference. An unrelated scorecard
revision does not invalidate research. The configured expiry still applies. Applying salary
rechecks these inputs and the latest draft revision under lock and preserves the scorecard.
No migration, environment change, automatic regeneration or paid verification call is required.


### External vacancies and staff resume intake

At vacancy creation, enable **External vacancy** for roles advertised outside WeHire. This choice is fixed for that vacancy. Existing vacancies remain candidate-portal vacancies. Paste the advertised role brief, prepare and review the weighted scorecard, and approve it. External scorecards must contain no mandatory rules; their questionnaire routes are unavailable and candidate portal listing/detail/self-application excludes them. Interview preparation and historical discovery retain their existing settings.

Assigned HR/hiring managers can open **External screening** in the vacancy studio or Administration → Vacancies → vacancy detail. Select up to 20 PDF/DOCX resumes per batch. Each file is validated and saved separately, with per-file errors and vacancy-scoped content/key deduplication. Uploading alone does not start screening. Select uploaded records and choose **Start screening** to use the existing leased extraction → matching → recommendation → quality workflow. Failed runs offer explicit retry; reloads only read saved progress. Recruitment automation must be enabled.

Each resume creates a dedicated application-like screening record without a candidate login account. The approved configuration is pinned; existing applications/results are not changed. Results appear in **Applications**, labelled **External screening**. Mandatory eligibility is not applicable; DISC/IQ are not required. These records are not added to the historical candidate vector index because they have no candidate account identity. File names provide display names; staff do not answer questions on behalf of candidates. No notifications or outreach are sent.

Scoped API (staff assignment required on every request):

- `POST /staff/vacancies` accepts `is_external: true` at creation only.
- `GET /staff/vacancies/{id}/external-screening?limit=20&offset=0` lists uploads and workflow progress.
- `POST /staff/vacancies/{id}/external-screening/uploads` accepts one multipart `file` and an `Idempotency-Key`; the UI batches files.
- `POST /staff/vacancies/{id}/external-screening/start` accepts `{ "application_ids": [123, 124] }` (1–20 IDs).
- Existing `POST /staff/vacancies/{id}/pipeline-runs/{run_id}/resume` explicitly retries a failed run. Mutations preserve CSRF.

Apply the forward migration before starting updated services (never reset database volumes):

```bash
docker compose build backend worker frontend
docker compose run --rm backend uv run --locked alembic upgrade head
docker compose up -d
```
No new environment variables are required. Two workers improve throughput; one worker processes queued tasks sequentially. Local tests: `uv run --locked pytest tests/test_external_screening.py`; PostgreSQL coverage requires `TEST_DATABASE_URL` pointing to a separate, empty test database.
