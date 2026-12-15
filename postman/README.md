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
- Optional `work_mode` (`on_site`/`hybrid`/`remote`) and salary range (`salary_min`, `salary_max`,
  `salary_currency` such as `MYR`, `salary_period` `month`/`year`; minimum ≤ maximum, otherwise 422).
  Salary-only edits keep the draft scorecard; work-mode edits retire it like other role changes.
  Optional `min_cgpa` (0–4.00) and `min_experience_years` (0–50) are staff thresholds; editing them
  retires the draft scorecard. Vacancy drafting no longer needs a `facts` object.
- No scorecard entry is required to save a brief. AI generation/revision/application endpoints are in the AI Scorecards folder.
- Detail returns `role_brief_errors`, `scorecard_errors`, `scorecard_state` and
  `scorecard_generation_available=true`. Saving is independent of final approval readiness.
- **Approval Pending** expects 422 for a newly created role-only draft with an assigned HR or hiring-manager session.
  Complete saved scorecards and mandatory-rule questionnaires can be approved by either
  assigned HR or assigned hiring managers; both roles require vacancy assignment and explicit review.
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
Set Postman's `allow_job_changes=true` and an assigned `vacancy_id`. The request key is automatic. Enqueue stores numeric `job_id`; Replay uses the same key/body.
Poll Status until terminal. The example transiently fails once before returning 42.

Default collection runs skip writes. The demo is staff-only, including for jobs linked
to candidate applications. Changing a payload with a reused key returns 409; no arbitrary
task types, owners, status fields, commands or URLs are accepted. Audit references and
safe failure codes are returned only to authorised staff. This is queue infrastructure,
not AI generation or candidate tracking.

## AI Scorecards (Step 7)

Sign in as assigned staff. Set `vacancy_id`, configuration `version_id`, current `revision`,
with the automatically managed request key. Enable `allow_ai_scorecard_changes=true` only for intended
writes. Generate returns a background job, not a completed scorecard. Poll Proposals or Status;
read the proposal and review notes. Revise requires the completed `scorecard_job_id`, an instruction
and its own automatically managed revision key. Reset for each additional revision as explained below. Apply only after review; it updates `revision`. Existing HR Approve remains
a separate action. Never store Alibaba credentials in Postman; configure the private server `.env`.
Model calls can incur charges. Default collection runs skip AI writes.

## LLM accounting

Jobs → Status and AI Scorecards → Status now return `llm_calls` and `llm_usage`.
Each provider request and worker retry has its own call row. Invalid output fails without automatic repair; historical repair rows remain readable. Totals sum only reported usage;
unknown values remain null. Only input_tokens, output_tokens and total_tokens are tracked.
Historical jobs may show `no_calls_recorded`. Access remains assigned-staff-only. No new
variables or endpoints are required; the status requests also validate the accounting response.

## Resume submission (Step 8)

The **Resumes** folder uses a candidate account and an owned application created/reused through Candidate Vacancies → Apply. Set `resume_application_id`; choose a local PDF/DOCX in
Upload Resume → Body → file and enable `allow_resume_uploads=true`. The generated `resume_request_key` is retained for retrying the SAME file/name. Submitted resumes are final: a new request key cannot replace them. Exact same-key retries remain safe. Upload returns `resume_document_id`; list/download
requests are private. Staff Resumes/Staff Download require assigned staff login. Vacancy browsing is authenticated; applying creates/reuses ownership. Uploading does not trigger extraction or screening. Reset write opt-in
after testing. Never commit real resumes, local file paths or populated credentials.

Resume Text and Staff Text return readable PDF/DOCX text through the same ownership/assignment
checks. The API no longer returns/stores resume hashes. Retry keys are stored plainly and the
server compares file bytes and submitted names directly. Scanned PDFs are flagged `needs_ocr`;
text-preview failures do not discard validated original files.


## Resume evidence (Step 9)

Sign in as assigned staff (the Resumes folder includes Staff Login). Set `resume_application_id` and `resume_document_id` to an authorised latest resume. The Resume evidence folder contains enqueue, history, status and evidence requests. Set `allow_extraction_jobs=true` only when ready to enqueue; `extraction_request_key` is generated/injected automatically and retained for retries. Set `new_idempotency_key=true` for an intentional new extraction. The enqueue pre-request script fetches the current CSRF token without exporting it. Save the returned `extraction_job_id`, then poll status until succeeded/failed. Evidence includes actual PDF page or DOCX structural references and quotations; it remains internal. Candidate sessions cannot access these endpoints. No scoring or DISC processing runs.


## Candidate vacancies

Sign in as a candidate, then run Vacancies and Vacancy to choose an active approved role (`candidate_vacancy_id`). Set `allow_self_application=true` and run Apply; CSRF is fetched automatically and the returned application ID populates `resume_application_id` and `candidate_application_id`. Repeated application reuses ownership; archived applications return 409. All IDs are server-validated; never provide candidate owner IDs. Admin application creation has been removed; review/archive requests remain.

### Mandatory Questions (Step 10 part 1)

Sign in as assigned staff; set `vacancy_id` and `version_id` to an active approved configuration.
GET Questionnaires first. To intentionally generate/revise, set `allow_questionnaire_jobs=true`;
these requests use the configured LLM and may incur charges. Request keys are generated automatically;
retries reuse the saved key. CSRF is fetched automatically.
Poll Question Status, then GET Questionnaires and select its saved `questionnaire_id` manually.
For revision, set the instruction; the revision request has its own managed key. Reset for subsequent revisions. Assigned HR must review all questions
and flags before enabling `allow_questionnaire_publish=true` and sending Publish Questions.
One immutable publication per configuration; candidates cannot answer yet. No provider calls are
made by the automated test suite. Do not enable write gates for an unattended collection run.

### Automatic request keys (all idempotent writes)

No manual key entry is required. Enqueue/Replay, scorecard generation/revision, resume upload,
resume extraction and mandatory-question generation/revision automatically inject `Idempotency-Key`.
Generation and revision have separate keys; Jobs Replay intentionally shares Enqueue's key.
Keys are retained after success, errors and timeouts so clicking Send again safely retries the same action.
Changing the target URL generates a fresh key; changing only the payload or file does not.

For an **intentional new action**, set the collection/environment variable `new_idempotency_key=true`,
then Send the intended request. The script generates a key and resets the flag to false. Use this for
a second generation, a later revision, a replacement resume or changed request contents. Alternatively,
clear the relevant `*_request_key` variable to generate another one. File contents cannot be inspected
by this script; a changed file at the same path still needs a reset. Do not reset after a timeout
unless you intend to create another operation. A changed payload with the old key may return 409.

Existing environment key overrides are updated as well as collection values; the actual outgoing
header is set directly to avoid stale variable substitution. Write opt-ins and CSRF checks remain
in place; skipped requests do not consume the reset flag. Reimport the updated collection to use
the scripts. Never commit populated credentials, private files or session values.

Mandatory Questions may return multiple question items for one `rule_id`. Each has its own
backend-assigned `id`, a per-rule `position` and the shared `combination` (`all` or `any`). Review
this policy with the individual condition wording before publication. Flags are exclusive with
questions for that rule. Answers and deterministic aggregation are implemented in Mandatory Answers below. Run the
forward migration `0012_question_conditions` via the existing explicit upgrade command.

## Mandatory Answers (Step 10 part 2)

Use the same `resume_application_id` and base URL/cookies as resume submission.
1. Candidate Login → Questions. This loads published questions, application-bound configuration,
   current answers and the latest submission ID. No internal eligibility results are exposed.
2. If an older no-resume application needs confirmation, review the role context and intentionally
   send Confirm Requirements, then Questions again. Existing bindings cannot be switched.
3. Set `allow_mandatory_answers=true`. Edit `eligibility_answers` as a JSON array using actual
   `question_id` values and `yes`, `no` or `need_to_discuss`. No answers are generated for you.
4. Send Save Answers. It is a full snapshot: omitted questions become unanswered. The key and
   CSRF token are injected automatically; retries reuse the same payload, previous ID and key.
5. Submitted answers are final. Reload Questions to view them; changes with a new key return 409.
   POST deliberately does not update the previous-ID variable, so Send again remains a safe replay.
6. Answer History shows retained candidate snapshots. Staff Login → Eligibility shows current
   per-rule All/Any states, reasons and historical evaluation snapshots for assigned staff only.

Concurrent updates based on an older snapshot return 409; reload before editing again.
Published flags/unanswered/Need to discuss remain unresolved for HR. Resume upload stays
independent. A newer vacancy configuration never silently replaces an application's requirements.
No automatic rejection, weighted ranking, semantic contradiction checks or post-screening follow-ups.

## Resume matching (Step 11)

Sign in as assigned HR or hiring manager. Use **Staff Resumes** to set the application/document
IDs, then finish **Resume evidence** extraction and read its saved extraction `id`.
Set `matching_extraction_id` to that ID and `allow_matching_jobs=true` only for an intentional
model request. **Resume matching → Run matching** obtains CSRF and injects/retains its own
`matching_request_key`; successful sends set `matching_job_id`. Poll **Matching status**, then
read **Matching history**. Set `new_idempotency_key=true` for a NEW action or changed extraction;
retry an uncertain response with the same key and body. Resume upload is not matching.
Unknown ratings/points and `final_total` remain null for partial results. Mandatory confirmations
and DISC never contribute points. These APIs do not rank, reject or make hiring decisions.

## Recruitment workflows (Step 13)
Use **Workflow runs** while signed in as assigned HR/hiring manager; select the intended
`pipeline_run_id`. Set `allow_pipeline_resume=true` only for an explicit recovery operation.
**Resume workflow** fetches CSRF automatically. It reuses active work under a row lock and
requires no manually typed idempotency key. Historical records never auto-process on listing.

## Screening review (Step 14)

Sign in as assigned HR/hiring manager. Use Screening review → Review queue and Review detail;
Review detail stores the current screening/recommendation IDs and review_context. For an existing
result, explicitly set allow_recommendation_jobs=true and send Recommend, then poll Recommendation
status. New automated uploads already enqueue this stage; no bulk historical generation occurs.
Refresh Review detail, inspect eligibility and warnings, then set review_outcome,
review_confirmed=true and allow_review_decisions=true before Save decision. Changed inputs return
409 and require renewed review. CSRF and request keys are injected automatically; keep the same key
for retries, and set new_idempotency_key=true only for a new operation. Review counts/filters are
page-scoped and do not imply ranking. `review_remark` is optional; blank remarks are sent as null.
No applicant follow-up or automatic hiring decision is sent.

## Documents — Step 16 RAG foundation

Sign in as HR/hiring manager, open Documents, set allow_library_writes=true deliberately, and select
a PDF/DOCX for Upload. IDs are saved automatically. Poll Job status, then Text preview/Download.
Without an embedding adapter/model/dimensions, Awaiting embedding configuration is expected;
retrieval returns 503. No project, vacancy or candidate ID is needed. Only uploader-owned files are
visible. Replace retains versions; Archive immediately removes the file from retrieval. Reindex
uses the current settings. Keys and CSRF are automatic; keep keys for retries and set
new_idempotency_key=true only for a new operation, replacement or deliberate reindex attempt.
Local Qwen embedding/reranking are selected in the shared root environment. Start the native
`model_service` first, recreate backend/worker to load settings, and explicitly reindex old documents.
The collection calls the authorised staff APIs, not the private model service directly.

## Project context — vacancy draft document selection

Sign in as assigned HR/hiring manager. Set `vacancy_id` and a **draft** `version_id`, upload or choose
your own document in Documents (sets `library_document_id`), then set `allow_context_changes=true`.
Run Context documents → Select document → Context documents (poll until the item is `ready`).
`context_selection_id` is saved automatically. Use latest version re-pins an `outdated` selection;
Remove selection deletes only the reference and never archives the document. CSRF is automatic; these
endpoints need no Idempotency-Key because select/remove are idempotent. Approved or archived versions
return 409; another staff member's document returns 404. `drafting.available` is now `true`; all selected sources must be Ready for document-backed drafting.

**AI Drafting (Step 17):** use an assigned staff session and set vacancy_id, version_id (configuration
ID) and its current revision. Vacancy Generate accepts a short brief; selected project context is
loaded from the saved selections. Poll Vacancy Status/History, then review and explicitly Apply.
Apply refreshes revision. Submit Preparation reuses the existing scorecard workflow. Interview
Generate/Revise requires an approved configuration; optionally add application_id pinned to it.
Poll Interview Status and explicitly Save after review. Generated keys persist for retries; set
new_idempotency_key=true before a changed body or intentional new generation. CSRF is fetched
automatically. No candidate answers, interview scores or automatic hiring decisions are created.

Salary Research folder: staff login → Research Salary → Research Status/History → review and Apply Salary directly (draft only), or Dismiss Research. Uses automatic CSRF/Origin and stable research keys; changing the resolved request body generates a new key, while resending unchanged data reuses the prior job. Set `new_idempotency_key=true` for deliberate fresh research with unchanged inputs. Configure Tavily only in the server root `.env`, never Postman/browser credentials. No real search is performed merely by importing the collection.

Complete preparation: use Recruitment workflow → Start preparation with the saved `version_id` and
`revision`, and set `allow_pipeline_start=true`. CSRF is injected automatically. Salary is optional
(`null` by default); opt-in uses the existing salary request shape and public-search confirmation.
Review/apply/approval/publication/save requests resume the graph; no approval is automatic.

IQ results: candidate uploads use multipart `provider` and repeated `files` entries (1–3
static PNG/JPEG/WebP, at most 5 MiB each). Select local files and enable the second/third entries only
when needed. CSRF and request keys are injected; `reuse_assessment_request_key=true` replays the same
unchanged batch. Upload queues interpretation automatically; staff can explicitly reinterpret using
the separate request. Candidate history excludes internal interpretations. Administrator application
filters use `application_recommendation_filter` and `application_decision_filter`, applied server-side
before pagination. Screenshots and reported fields do not affect screening or recommendations.

Required inputs: send a resume, the built-in DISC questionnaire, and IQ screenshots for the same
`resume_application_id`. Responses expose `completion.complete`, `received` and `missing`;
both assessment types are required, independently of interpretation success. Check Candidate
history after submitting all items. Resume screening and recommendation categories remain separate.

Salary result responses include `interpretation.proposal` (AI range, cited source IDs and rationale).
`calculation.minimum/maximum` are the validated AI proposal that approval/application use;
`calculation.benchmark` is a separate median reference with informational endpoint differences.
Insufficient/unsupported proposals cannot be approved or applied. Request bodies are unchanged.

Assessment completion also includes `processing.disc` and `processing.iq`. `complete` and
`received` describe file receipt only; check `processing` for failed, queued, running,
awaiting_staff, needs_review or succeeded interpretation. A failed latest job must not be
represented as successful assessment completion. Screenshots remain stored for staff review.

Salary research: omit `internal_min`/`internal_max` from new requests. Save your preferred salary
once in Define the role. The backend automatically freezes it for comparison when both limits
and currency/pay period match; otherwise research proceeds without comparison. Stored historical
research retains its original comparison. No separate internal salary-band form remains.


Candidate Discovery Part 1: sign in as assigned staff, set `vacancy_id`, approved `configuration_id`
and (for indexing) `candidate_extraction_id`. Set `allow_candidate_discovery=true` only after reviewing
the target; scripts fetch CSRF and generate/preserve index request keys. Preview uses local Qwen and returns
at most 10 distinct authorized historical people with evidence references, without scores/categories.
Source vacancy assignments are still required. Queue index requests return `candidate_discovery_job_id`;
use the status request to poll. Set `new_idempotency_key=true` only for intentional new indexing work.
This folder does not run a historical backfill or mutate recruitment records.


Candidate Discovery Part 2: `Saved discovery history` and `Saved potential candidates` only read saved
runs/results. `Refresh potential candidates` is opt-in with `allow_candidate_discovery=true` and can
incur up to 5 candidate model evaluations. Requires the latest approved `configuration_id` and assigned source
records. CSRF and Idempotency-Key are injected automatically; `discovery_run_id` is captured. Keep the
same key for retries; set `new_idempotency_key=true` for an intentional new run. Automatic generation
runs once per newly approved configuration, never on page reload. Runs are owner-private, and failed/
unavailable outcomes have no fit category. No applications, outreach or hiring decisions are created.

### Final candidate submissions and six-month reapplication

Apply reuses the active application during the six-calendar-month cooldown. After that cutoff,
Apply creates a fresh application pinned to the latest approved configuration; retain the returned
application ID for uploads. Archived attempts still count toward the wait. The response includes
`reapply_available_at` in Malaysia display time. Resume contexts expose separate per-kind assessment
upload permissions, so submitting a resume does not close missing DISC/IQ uploads. Each input can
be submitted only once; exact original-key retries are safe, replacements/new-key edits return 409.
Apply migration `0034_application_reapplication` before testing; never modify timestamps in an
existing database to simulate the cutoff (use the isolated mocked tests instead).

## Built-in DISC questionnaire

The **Built-in DISC** folder loads the supplied 28 groups and submits complete responses.
Use the candidate's session and `resume_application_id`. The sample POST body contains synthetic
choices: replace them with the intended responses and explicitly set
`allow_builtin_disc_submission=true` before sending. The request automatically retains a
`builtin_disc_request_key` for exact retries; a new key does not permit edits/retakes. The request fetches the session CSRF token automatically before submission. Both most_like and least_like are zero-based statement
indexes 0–3; they must differ. Include group IDs 1–28 exactly once.

Successful responses return saved answers and custom deterministic scores, as described below.
Only the first built-in response locks the questionnaire; historical external DISC reports do not.
External DISC links and new report uploads are no longer offered. Apply migrations through
`0036_builtin_disc_reports` before using the built-in profile and commentary extension.

### Custom DISC profile and commentary

Apply `0036_builtin_disc_reports`. Completed responses now return deterministic custom scores and,
when configured, queue background AI commentary. Existing response GETs never create jobs. The
Built-in DISC folder also offers **Generate DISC commentary** for an already submitted response.
Enable `allow_disc_commentary=true` deliberately, then send the request; it fetches CSRF and retains
a request key automatically. It may consume model tokens. Repeated active requests reuse the job;
refreshing the questionnaire GET polls saved status/results without calling the model. Career examples
are illustrative self-reflection suggestions, separate from recruitment decisions and real vacancies.

### Built-in DISC only

Candidates now complete DISC only through the 28-group WeHire questionnaire. External DISC test links and report uploads are retired (the multipart DISC upload route rejects new requests). The external test catalogue and its administration accept IQ links only. Historical DISC reports and images remain available through existing authorised history/media APIs, but do not satisfy DISC completion or prevent a first built-in questionnaire response. IQ uploads and links are unchanged. No new migration or environment setting is required for this retirement.

External resume screening: use the External vacancy switch at creation, approve its scorecard, then set `external_vacancy_id`. The new folder supports listing, single-file upload (batch through the UI) and explicit Start. CSRF and upload keys are generated automatically; set `new_idempotency_key=true` for a different file and `allow_external_screening_jobs=true` before Start. Set `external_application_ids` to a JSON array of up to 20 uploaded IDs.
