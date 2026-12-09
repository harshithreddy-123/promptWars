# Deployment and Security Notes

## Required deployment configuration

1. Use Supabase Auth and PostgreSQL with pgvector. Apply [`../supabase/schema.sql`](../supabase/schema.sql) before API startup.
2. Set `DATABASE_URL` to the PostgreSQL driver URL and `SUPABASE_RLS_ENABLED=true`. The application requires an authenticated DB role that may `SET LOCAL ROLE authenticated`.
3. Configure `SUPABASE_URL` and `SUPABASE_ANON_KEY` on the backend. Set `SUPABASE_STORAGE_ENABLED=true` only after confirming the private `item-photos` bucket and policies.
4. Configure `GEMINI_API_KEY` for description extraction, optional image analysis, and verification. Configure model packages/weights for OpenCLIP and Sentence Transformers. Optionally set `GOOGLE_MAPS_API_KEY` for report-location geocoding.
5. Configure `REDIS_URL` for shared rate limits across API instances. Without it, process-local limits do not coordinate.
6. Configure SMTP credentials only in the backend secret store. SMTP `sent` means the server accepted the send attempt, not that the recipient received it.
7. Set exact HTTPS `CORS_ORIGINS`, TLS, database connection limits, backups, logs, alerts, and provider quotas for the deployment.
8. Keep `DEMO_MODE_ENABLED=false` in production. It defaults to enabled for SQLite and disabled for PostgreSQL; demo endpoints use synthetic reports, generated illustrations, a fixed synthetic verification clue, and do not persist data. Demo verification calls still use Gemini when configured.

Never put Gemini credentials, the Google Maps key, Redis/database credentials, SMTP secrets, a Google OAuth client secret, or a Supabase service-role key in the Vite frontend. MapTiler uses a public browser token by design; it is visible in the built assets, so restrict its allowed origins and usage in MapTiler. `VITE_GOOGLE_CLIENT_ID` is public browser configuration; Google ID tokens are exchanged server-side with Supabase Auth. Configure the Google client ID and secret in Supabase Authentication → Providers → Google. This application uses Supabase's anon key from the backend for Auth/Storage calls and does not require the service-role key.

## Implemented controls

- Supabase access tokens are validated with Supabase Auth for protected API requests. Refresh/sign-out are server-side API operations.
- Administrative access comes only from `app_metadata.role=admin`; registration cannot assign this role.
- PostgreSQL requests set transaction-local JWT claims and the `authenticated` role. A backend-only `casefile_internal` claim gates data mutations after bearer validation, while SQL policies restrict report creation, private clues, match updates, verification, notifications, recovery events, and storage objects.
- Public item responses use an allowlist and do not include owner IDs, private clues, embeddings, verification data, or storage paths.
- Match-map coordinates are available only to match participants/admins through an authenticated endpoint and are rounded to approximately block-level precision.
- Only authorized admins can generate verification questions, evaluate answers, and change recovery states. Evaluation always records `human_review_required`; transition to recovery requires an evaluated verification and explicit human admin action.
- Reports validate and normalize fields; private clues are separately stored; duplicate reports and duplicate matches are constrained; report creation and recovery changes use transactions.
- Uploads accept JPEG, PNG, or WebP only; bytes are decoded and format-checked, with a 5 MB and 20-megapixel cap. Supabase Storage is private and owner-folder scoped.
- Auth, image, verification, and general API requests are rate limited. Redis failures fail closed with HTTP 503.
- Audit events record actions and resource IDs without private clue/answer text. Provider and database errors are logged without returning raw exception details to clients.

## Privacy and operational limitations

- Verification clues and claimant answers are sent to Gemini when a reviewer runs evaluation. Update privacy disclosures and provider agreements accordingly; do not use real sensitive identifiers as clues.
- Gemini receives uploaded images when multimodal image analysis is enabled; Google Maps receives report location text when geocoding is enabled. Disclose these transfers and provider handling to users.
- Original image bytes are stored when private Storage is enabled; EXIF stripping, malware scanning, moderation, retention cleanup, and a user deletion workflow are not implemented.
- Supabase Auth tokens live in browser `sessionStorage`, not an HttpOnly cookie. Keep the frontend free of unsafe HTML/script injection and use a strict content security policy at the hosting layer.
- RLS policies and the role-switching DB connection are defined but were not validated against a live Supabase project in this workspace. Test grants, claims, storage policies, signup confirmation, token refresh, concurrent writes, and backup restoration in staging.
- SQL schema setup is currently manual; there are no versioned database migrations.
- Private Storage upload precedes the database commit. The API attempts cleanup on commit failure, but cleanup itself can fail and leave an orphaned private object.
- Rate limiting trusts the immediate ASGI client address. Configure the reverse proxy/ingress so the application receives a trustworthy client IP; do not blindly trust caller-supplied forwarding headers.
- Notifications have duplicate suppression and persisted status but no durable queue, retry policy, or delivery callback.
- Similarity scores and qualitative confidence tiers are ranking aids, not calibrated probabilities. Do not use them as autonomous ownership decisions.
- Google Maps geocoding is optional and its successful results are cached in-process; geographic matching still uses Haversine. No Google map visualization or route-distance API is integrated.
- The guided demo has separately rate-limited `/api/demo/*` endpoints. Its generated sample illustrations and seeded reports are not real user content; provider failures remain visible, and the final human confirmation is a page-local demo action rather than a persisted recovery.

The current security review found no substantiated exploitable vulnerability in the reviewed implementation. It confirmed the earlier answer-oracle exposure is mitigated for non-admin callers by restricting question generation and evaluation to the Supabase-admin role. This is not a substitute for live penetration testing, database-policy verification, or ongoing dependency monitoring.
