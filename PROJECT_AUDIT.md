# CASEFILE Project Audit

## Executive summary

CASEFILE is a functioning full-stack lost-and-found application with six meaningful agent roles, hybrid matching, authenticated workflows, private-clue handling, and a cinematic React interface. The repository has materially advanced beyond the earlier MVP audit. The backend test suite and frontend production build pass, but the project is **not yet production-verified or complete against all seven PromptWars criteria**.

The largest remaining gaps are live Supabase/PostgreSQL/RLS validation, no Google Maps route-distance API, no frontend automated test suite, unpaginated list endpoints, absent Gemini/embedding result caching, and operational work such as durable notification retries, migrations, and image sanitization.

## Scope and evidence

Reviewed the current source, SQL schema, dependencies, configuration examples, documentation, tests, and React/CSS UI. Relevant implementation is in `backend/app/`, `frontend/src.jsx`, `frontend/design-system.css`, and `supabase/schema.sql`.

Validation performed for this audit:

- `py -3.13 -m pytest -q`: **47 passed**, including Google identity-token endpoint validation.
- `npm run build`: **passed**; Vite reports a Tailwind content-configuration warning.
- Browser inspection: intro reaches its final phase after about 5.4 seconds; skip and enter controls work; reduced-motion mode makes the intro immediately actionable; the landing page had no horizontal overflow at the tested 360 px and 375 px widths.
- Provider, authentication, PostgreSQL, Supabase RLS/storage, and production deployment behavior were not live-tested. Backend provider tests use fakes/mocks. Authenticated dashboard and recovery flows were not manually exercised with a real Supabase account.

## Findings

### 1. Code quality and architecture

**Implemented:** FastAPI/Pydantic request handling, SQLAlchemy persistence, Supabase authentication/storage helpers, rate limiting, specialist agent classes, and React UI components are present. Core matching and data access are separated into `backend/app/agents.py`, `backend/app/db.py`, and `backend/app/main.py`.

**Remaining:** `backend/app/main.py`, `backend/app/agents.py`, and `frontend/src.jsx` each contain many responsibilities in a single large file. Route orchestration and business workflow logic are not fully separated into service modules. There is no frontend test/lint script. This is maintainability risk, not evidence that the current build is broken.

### 2. Security and privacy

**Implemented:** Supabase bearer-token validation, server-controlled admin role checks, report ownership checks, separate private-clue storage, public response allowlisting, image format/size/dimension checks, endpoint-specific rate limits for expensive report/image/verification calls, audit events, and human-gated recovery are implemented. Relevant evidence is in `backend/app/main.py`, `backend/app/supabase_client.py`, `backend/app/rate_limit.py`, `backend/tests/test_security.py`, `backend/tests/test_api.py`, and `supabase/schema.sql`.

**Remaining:**

- The SQL policy `"public report details are readable"` permits `SELECT` on all `public.items` rows to the `authenticated` database role. The HTTP API deliberately filters fields, but the deployed Supabase Data API grants, schema exposure, and key distribution have not been verified. Confirm that clients cannot bypass the API and read columns such as `owner_id`, embeddings, or `image_storage_path`; if direct Data API access is possible, replace broad table access with a restricted view or narrower grants/policies.
- Live RLS role switching, Supabase Storage policies, grants, and backup/restore behavior have not been tested against a staging project.
- Upload handling does not strip EXIF metadata, scan for malware, or implement retention/deletion.
- Browser tokens are stored in `sessionStorage`; production CSP and hosting headers remain deployment responsibilities.
- No penetration test or external security certification was performed.

### 3. Efficiency and scale

**Implemented:** PostgreSQL pgvector HNSW indexes and bounded candidate retrieval are present; OpenCLIP and Sentence Transformer models are loaded once per process; CPU/model inference and SMTP are moved off the event loop; duplicate report/match/notification constraints reduce repeated work. Successful Google Maps geocoding results are cached in-process for 24 hours (up to 256 locations).

**Remaining:** `/api/items` and `/api/matches` do not expose pagination. Identical descriptions/images may repeat Gemini and embedding work; there is no provider-result cache or durable deduplicated job queue. SQLite and the in-process rate-limit fallback are single-instance/local options, not production multi-instance services. No load or concurrency benchmark was run.

### 4. Testing

**Implemented and verified:** 45 backend tests cover specialist agents, multimodal-image request/validation behavior, Google Maps geocoding/cache behavior, matching, security controls, API workflows, and demo/provider-unavailable behavior. `backend/tests/test_matching_quality.py` evaluates six clear synthetic cases and separately excludes two ambiguous cases; its threshold assertions are dataset evidence, not a production performance guarantee.

**Remaining:** There is no automated React/browser test suite or accessibility audit. External provider calls, database RLS, PostgreSQL/pgvector query plans, and storage policies are mocked or unverified. No live end-to-end deployment test was run.

### 5. Accessibility and responsive UI

**Implemented and observed:** Semantic headings, labels, accessible button names, error roles, responsive breakpoints, keyboard-operable native controls, and `prefers-reduced-motion` support are present. The cinematic intro has skip/enter controls and no sound autoplay; room tone is user-activated.

**Remaining:** Keyboard-only workflows, screen-reader announcements, focus order, measured color contrast, and automated WCAG checks have not been validated. Manual viewport checks cover the landing page, not every authenticated page or all form states.

### 6. Alignment with lost-and-found

**Implemented:** Lost/found reporting, image and description analysis, ranked explainable candidate matches, location/time/category comparison, private ownership questions/evaluation, notifications, recovery-state tracking, and human confirmation are connected through API-backed workflows. AI never approves ownership. The guided backpack demo uses clearly labeled simulated records and generated illustrations; it does not persist reports or claim a real recovery.

**Remaining:** Claimant self-service for answering verification questions is not implemented; an authorized reviewer currently operates the verification workflow. Email is the only delivery channel and notification retry/delivery receipt handling is incomplete. The demo has simulated scenario data by design, while provider stages remain unavailable when not configured.

### 7. Google services

**Implemented:** Gemini is used for structured text extraction, private verification, and optional multimodal visible-attribute analysis of uploaded images; its API key is server-side. Optional Google Maps Geocoding resolves free-text report locations when coordinates are omitted. Maps and Gemini failures/unavailable states are surfaced rather than replaced with invented outputs.

**Remaining:** MapTiler renders interactive maps when an origin-restricted browser token is configured; without it, the UI shows a labeled schematic. Google Maps geocoding remains optional; route-distance calculation is not integrated and Haversine is used. Live Google/MapTiler behavior remains untested.

## Audit conclusion

The application has real, testable functionality and an honest UI, but should be treated as a strong prototype rather than a production-certified service. The roadmap prioritizes closing privacy/deployment validation, required Google-service gaps, efficiency, and frontend testing without replacing working features. Do not describe synthetic evaluation results or qualitative match confidence as calibrated probabilities.
