# CASEFILE Implementation Roadmap

This roadmap reflects the current repository and the audit in [PROJECT_AUDIT.md](PROJECT_AUDIT.md). Preserve the existing API and honest fallback behavior; do not replace unavailable integrations with synthetic success.

## Completed and validated locally

- Six specialist workflow roles: image intelligence, description intelligence, match detection, ownership verification, notifications, and recovery coordination.
- OpenCLIP image vectors/zero-shot labels; Gemini structured description extraction; Sentence Transformer text vectors.
- Optional Gemini multimodal image attribute analysis and Google Maps geocoding when server-side keys are configured; explicit unconfigured/error states, with Haversine/text location fallback.
- Optional MapTiler interactive map rendering from authenticated, rounded match coordinates; the token is a restricted public browser token and the schematic remains as fallback.
- Configurable hybrid scoring, missing-signal weight normalization, geographic/time/category signals, explanations, conflicts, ambiguity, and synthetic precision/recall/F1 evaluation.
- Supabase Auth integration, protected APIs, owner/admin checks, private clues, image validation, RLS SQL policies, audit events, rate limiting, and human-confirmed recovery.
- React landing, authentication, report, match, analysis, verification, recovery, notification, admin, analytics, and stateless demo views.
- Cinematic introduction, skip/enter controls, user-activated sound, reduced-motion handling, backend-driven resolved-case messaging, responsive landing layout.
- Backend suite: 45 tests pass. Frontend production build passes; mobile browser check found no landing overflow at tested widths.

## Priority 0 — deployment privacy and readiness

1. Apply `supabase/schema.sql` to a staging project. Verify schema grants, RLS under the actual PostgreSQL role and API claims, private Storage rules, and that direct Supabase Data API access cannot expose restricted item columns.
2. Verify signup/confirmation, login, refresh, logout, role claims, owner isolation, admin authorization, recovery state transitions, and private image access with real staging accounts.
3. Configure HTTPS, exact CORS origins, CSP/security headers, secret management, backups, restore procedures, Redis, SMTP, log retention, and provider quotas. Keep demo routes disabled unless intentionally enabled.
4. Run deployment smoke, concurrency, and recovery tests before any public launch.

## Priority 1 — close explicit product and evaluation gaps

1. Extend optional Google Maps usage to route-distance comparison; keep Haversine as the clearly labeled fallback.
2. Add React component/browser tests for intro skip/enter/reduced motion, authentication error/success handling, report validation/upload, match evidence, recovery gating, and mobile navigation.
3. Add pagination (bounded page size and stable ordering) to item/match list APIs and the corresponding frontend consumers.
4. Cache deterministic image/text embeddings by content hash and cache Gemini extraction by normalized input with a bounded TTL; test cache invalidation and provider-failure behavior.
5. Add automated accessibility checks and keyboard/screen-reader manual test instructions.

## Priority 2 — operational durability

1. Introduce versioned database migrations and a tested SQLite/PostgreSQL upgrade path.
2. Move notifications to a transactional outbox/queue with idempotent retries, dead-letter handling, and provider delivery callbacks.
3. Add EXIF stripping, malware scanning/moderation hooks, retention cleanup, and user-driven deletion.
4. Build a claimant-facing private verification-response flow with attempt limits, audit history, and reviewer-only decisions.
5. Split large route, agent, and React modules into focused service/component files where changes can preserve current API contracts.
6. Add provider quota/timeouts, observability/alerting, load tests, and an evaluation set based on consented adjudicated cases before calibrating thresholds.

## Acceptance evidence and cautions

- `py -3.13 -m pytest -q`: 45 passing tests on the current workspace.
- `npm run build`: passing production build; a Tailwind content-configuration warning remains.
- Browser verification covered the landing intro, skip/enter, reduced-motion entry, and landing-page horizontal overflow only.
- Synthetic matching metrics do not establish real-world precision/recall. Similarity scores and confidence labels are not probabilities.
- Live Gemini multimodal, OpenCLIP model downloads/inference, Supabase, PostgreSQL/pgvector, Google Maps, SMTP, and Redis have not been verified with production credentials/services in this workspace.
