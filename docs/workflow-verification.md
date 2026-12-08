# Workflow verification and recovery

Step 20 verifies the current product. It does not add screening features or authorise live paid calls.
Providers and search responses in the automated suite are synthetic; this is distinct from accepting
Alibaba OCR, Tavily results or native Qwen inference against real deployments.

## Repeatable verification

Start Docker Desktop and ensure the existing PostgreSQL service is healthy. From the repository root:

```bash
docker compose build backend frontend
docker compose up -d --wait postgres
cd backend
uv run --locked python -m scripts.verify_workflow
```

The runner generates a random `wehire_verify_*` name and creates a **new empty** database using
`template0`. It passes the URL privately to a one-off backend container using the existing Compose
network/image. The test fixture applies migrations from baseline to head, upgrades again and checks
SQLAlchemy/Alembic drift. Each invocation retains its test database and schemas for inspection. It has
no reset/drop/volume-removal path. Do not migrate a test database before this suite or reuse one from
an earlier run. A failed run also retains its database. Real chat/search keys are not forwarded to the
test container, local live-model checks are disabled, and normal automation is off except where a
specific test explicitly enables it with mocked responses. No application worker service is started.

For the focused connected workflow and worker recovery checks:

```bash
uv run --locked python -m scripts.verify_workflow --suite pipeline
```

The runner expects the Compose PostgreSQL service and backend image to exist; it does not restart
or reconfigure the user's backend/frontend/worker. The ordinary backend test command without
`TEST_DATABASE_URL` skips PostgreSQL checks and must not be reported as database acceptance.

Other independent checks:

```bash
# From frontend/
npm run lint -- --quiet
npm run build

# From model_service/: uses test doubles, does not download/load Qwen weights
uv run --locked python -m pytest -q

# From repository root: runtime status, not proof of workflow correctness
docker compose ps
```

## Coverage matrix

| Behaviour | Evidence |
| --- | --- |
| Actual LangGraph conditional routes dispatch one stage; rebuilt graphs read saved state | `test_graph_contracts.py`, `test_pipeline.py` |
| Vacancy drafting, optional salary, scorecard, approved questionnaire and interview gates | `test_pipeline.py`, drafting/salary/questionnaire API and PostgreSQL suites |
| Candidate-safe approved vacancy browsing and session-derived self-application | `test_candidate_vacancies.py`, `test_workflow_acceptance.py` |
| Candidate answers belong to pinned questionnaire/configuration; eligibility stays separate | eligibility API/PostgreSQL suites; connected acceptance test |
| Multipart original upload queues extraction automatically; replay reuses the run | `test_workflow_acceptance.py`, documents tests |
| Extraction → matching → Decimal scoring → recommendation → quality check | `test_workflow_acceptance.py`, `test_pipeline.py`, evidence/matching/review suites |
| One bounded quality rerun; persistent findings end in manual review | `test_pipeline.py`, `test_quality.py`, review API tests |
| Saved results survive reconstructed Worker objects and checkpoint replay | connected acceptance test; pipeline, evidence/matching/LLM-call PostgreSQL tests |
| Real process crash, lease expiry, stale completion and graceful shutdown | `test_jobs_postgresql.py` |
| No duplicate results, calls or effects after concurrent requests/retries | jobs, pipeline, scorecard, questionnaire, matching and assistant PostgreSQL suites |
| Required DISC/IQ receipt, separate interpretation and no change to screening points | connected acceptance test; assessments API suites |
| Candidate/staff assignment isolation, CSRF and immutable history | auth/admin/vacancy/review/assistant API and PostgreSQL suites |
| PostgreSQL vector dimensions, scoped retrieval, archive/replacement/reindex | library and local-model adapter suites; embeddings/reranker mocked |
| Human shortlist/hold/reject and replay-safe decision history | connected acceptance test; review API/PostgreSQL suites |

The new connected acceptance test uses real FastAPI HTTP requests/session cookies and the actual
PostgreSQL worker. It rebuilds the worker between stages, then verifies the persisted quality result,
human decision, separate assessment interpretation and retained original after résumé replacement.
The original-file upload acknowledgement does not wait for AI processing.

## Interpreting runtime states

- `ready` on a workflow means background processing finished, **not** that quality passed or a
  candidate was selected. Check the separate quality verdict and human decision.
- Human approval/publication/save gates persist without holding a worker. Use the relevant staff
  controls; repeatedly invoking a run does not authorise applying/approving a proposal.
- `manual_review` is a quality verdict, not a worker deadlock. A critical issue can trigger one bounded
  matching/recommendation rerun; remaining issues require staff attention.
- `processing_issue` is a backend availability/freshness label. It can also appear while results are
  pending; it is not a low-suitability finding. Inspect the scoped job/run failure code and source IDs.
- Model-output repair is disabled. Invalid output fails on its first response, with diagnostics and
  actual usage retained. Temporary provider errors may use bounded worker retries.
- Required assessment receipt and interpretation success are different. A failed interpretation must
  remain visible even when all three upload artifacts have been received.

## Safe recovery

1. Inspect service health (`docker compose ps`) and safe worker logs
   (`docker compose logs --tail 100 worker`). Do not publish credentials, files or raw prompts.
2. Inspect the application's scoped run/status and latest failed job through the staff UI/API:
   `GET /staff/vacancies/{vacancy_id}/pipeline-runs`. Verify the exact application/document/configuration.
3. Resolve configuration/provider/permissions problems first. For a paused human gate, review the
   proposal and use its authorised approval/publication/save action.
4. For a failed or blocked run, use its authorised Resume/retry control, backed by
   `POST /staff/vacancies/{vacancy_id}/pipeline-runs/{run_id}/resume` with CSRF. This can consume
   tokens/search credits in a real configured deployment. Replays reuse active work; never edit
   job states, checkpoints, approved configurations or results directly in SQL.
5. After a genuine worker crash, restart the worker and allow lease expiry/recovery. Existing fencing
   rejects stale completion attempts. Inspect the recovered result and audit records rather than
   repeatedly enqueueing new jobs. Uncertain external requests may repeat; billing is not exactly-once.
6. Replacements create new screening runs while preserving originals/history and the application's
   pinned approved configuration. Historical submissions are not bulk-processed by enabling automation.

No recovery procedure requires `docker compose down -v`, deleting volumes, truncating tables,
rewriting historical migrations or resetting an existing database.

## Browser and deployment acceptance

Run browser checks with synthetic candidate and assigned/unassigned staff accounts in an isolated
database. Cover vacancy preparation/review, browse → apply → answers/upload, progress updates,
Quality check visibility, human decisions, collapsed Processing details, original downloads, DISC/IQ
screenshots, mobile layout and keyboard interaction. Do not click live generation/research controls
on existing records merely to test the UI. A production build or HTTP 200 alone is not a browser test.

## Verification record — 8 December 2026

- Full Docker backend/PostgreSQL/pgvector regression suite: **1,014 passed, 5 skipped** in
  **195.15 seconds**, against newly created `wehire_verify_7f85c210f075e3a5`. Baseline-to-head
  migration, repeated upgrade and schema-drift checks passed. No new Step 20 migration is needed.
- Connected workflow/worker suite: **35 passed** in a new PostgreSQL database, including real
  worker crash/restart checks and the new candidate-to-quality-to-human-decision journey.
- Frontend lint and production build: **passed**. Model-service mocked tests: **2 passed**.
- Isolated running Next.js/FastAPI HTTP checks: **passed** for sign-in, session/CSRF handling,
  proxy health, staff review, candidate pages/ownership and separate assessment completion.
  The two temporary application containers were removed afterward; their test data was retained.
- Visual browser acceptance: **unavailable** because the browser-access host could not connect.
  Animations, layout, keyboard interactions and complete UI clicking remain unverified.
- Alibaba/Tavily live calls and live local Qwen inference: **not run**. Provider responses and
  embeddings in automated checks were mocked; these results do not establish provider availability,
  real OCR accuracy or billing accuracy.

Four SQLite-only trigger checks intentionally skip because their PostgreSQL equivalents are covered in the database suites;
local Qwen inference also skips unless explicitly enabled. Test isolation now explicitly supplies
empty model configuration where expected and avoids treating a concurrent heartbeat transaction as
an open transaction in the provider's calling thread. Dedicated lease-expiry/fencing tests remain.
No production limits, schemas, migration history, environment values or existing records were changed.
The only product change corrects outdated matching-panel text claiming no quality agent exists.

The existing PostgreSQL maintenance database reports a collation-version mismatch. It was not
modified/refreshed during verification; new databases use `template0` with the `C` locale.
