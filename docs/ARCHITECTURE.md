# Casefile Architecture

## Request and agent flow

1. Supabase Auth issues user access/refresh tokens. Email/password credentials are exchanged by the backend; Google Identity Services provides an ID token that the backend exchanges with Supabase Auth. The React app keeps Supabase tokens in the current browser session and sends bearer access tokens to the FastAPI API.
2. FastAPI validates access tokens against Supabase Auth on protected routes. For PostgreSQL requests, it sets the `authenticated` database role and transaction-local JWT claims, including a backend-only mutation claim, so RLS policies are active without giving client JWTs direct write access. A match-location endpoint authorizes match participants/admins and returns rounded coordinates only.
3. Reports are normalized and validated. Private ownership clues are stored separately from public item fields. An owner-scoped report fingerprint and unique constraints suppress duplicates.
4. Description Intelligence asks Gemini for structured attributes and obtains a semantic vector from Sentence Transformers. Invalid provider output is not presented as valid extracted data; provider failures are surfaced as partial/unavailable status.
5. Image Intelligence verifies decoded image type/size, calculates an OpenCLIP image vector, ranks a fixed zero-shot item-label set, and calculates approximate color and aspect-ratio attributes. When Gemini is configured, it also receives the uploaded image for structured visible-attribute reasoning; provider status is returned explicitly. Image vectors and attributes are stored separately from public item text.
6. When report coordinates are missing and Google Maps is configured, location enrichment geocodes the supplied location text. Match Detection combines available visual and semantic similarities with coordinate or text-based location, time, category, and attribute evidence. Coordinate distance uses Haversine; missing signals are omitted and weights renormalized. PostgreSQL/pgvector searches up to 100 nearest candidates per vector plus recent candidates; SQLite is a small local/test fallback.
7. Ownership Verification uses only private clues to draft questions and evaluate submitted answers. It returns evidence/suspicion indicators and requires human review; no AI response approves ownership.
8. Notification creates a unique per-recipient/match/channel record, attempts SMTP delivery, and records the result. SMTP acceptance is reported as `sent`, not as verified final delivery.
9. Recovery Coordination enforces persisted state transitions. Only an authenticated Supabase administrator can change status; evaluated verification evidence is required before human review/handover, and an admin must explicitly confirm recovery.

## Components

- **Frontend:** React, Vite, Framer Motion, MapLibre GL, Google Identity Services, session-scoped Supabase tokens, server API data; no Gemini, Google Maps, Redis, database, OAuth client secret, or Supabase service-role secrets. The public Google OAuth client ID and origin-restricted MapTiler token are browser configuration.
- **API:** FastAPI/Pydantic, request limiting, structured validation, generic error responses, transactions, and audit events.
- **Data:** SQLAlchemy models. PostgreSQL with pgvector is the target; the supplied schema defines HNSW vector indexes and RLS. SQLite is retained for isolated tests and local development.
- **Storage:** Optional private Supabase Storage bucket. Uploads are limited to JPEG/PNG/WebP, 5 MB, and 20 megapixels. Without Storage configuration, photos are analyzed in memory and not retained.
- **AI and location providers:** OpenCLIP image embedding / fixed-set zero-shot ranking; optional Gemini text, image, and verification reasoning; Sentence Transformers semantic embedding; optional Google Maps Geocoding with an in-process 24-hour success cache; optional MapTiler map tiles using rounded, authorized coordinates.
- **Ops:** Redis-backed shared rate limiting when configured; process-local fallback otherwise. SMTP is synchronous through a worker thread.

## Matching score

Default configurable weights are visual `0.40`, description `0.30`, location `0.15`, time `0.10`, category `0.05`. Available weights are renormalized for each comparison. Attribute conflicts are reported and affect the description signal when both records contain attributes. The 0–100 result is a ranking similarity score, **not a probability**. Confidence labels are qualitative heuristics and are not calibrated.

## Trust boundaries and privacy

- Public item responses omit owner IDs, private clues, verification answers, and storage paths.
- Match map coordinates are only returned to an involved report owner/admin and rounded to three decimal places; tile requests use the MapTiler public token, which must be origin-restricted.
- Verification routes require a Supabase `app_metadata.role=admin` claim. Never use user-editable metadata to assign administrator roles.
- Images are stored in a private bucket with owner-folder policies; original uploaded bytes are retained when storage is enabled.
- Gemini receives report descriptions, uploaded images when multimodal analysis is enabled, and (when an administrator starts verification) private clues and submitted answers. Google Maps receives report location text when geocoding is enabled. Review provider data handling and disclose these transfers to users.
- Audit events store action/resource identifiers and limited status metadata, not private clue/answer contents.

## Known gaps

- The verification UI is reviewer-operated; a dedicated claimant question/answer experience and reviewer queue are not implemented.
- SMTP is a direct send attempt with no durable queue, retries, or provider delivery receipts.
- No virus/malware scanning, EXIF stripping, or image moderation is integrated.
- Google Maps is not used for route-distance scoring; distance uses Haversine. If MapTiler is unconfigured or unavailable, the UI falls back to a labeled schematic map.
- The PostgreSQL schema is provisioned with SQL rather than versioned migrations. Live Supabase/PostgreSQL/RLS behavior must be validated in the deployment project.
- Real external provider credentials/models are not part of automated tests; tests mock provider/model calls.
