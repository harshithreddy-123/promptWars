# Casefile — Lost & Found Detective

Casefile is a responsive lost-and-found platform with a hybrid matching engine, six specialist agent roles, private ownership verification, and human-controlled recovery workflows.

Project readiness and evaluation evidence are documented in [PROJECT_AUDIT.md](PROJECT_AUDIT.md), [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md), [FEATURE_STATUS.md](FEATURE_STATUS.md), and [PROMPTWARS_SCORING.md](PROMPTWARS_SCORING.md).

## What is implemented

- **Supabase Auth** for registration, sign-in, token refresh, and protected API access.
- **PostgreSQL + pgvector** for 384-dimensional Sentence Transformer vectors and 512-dimensional OpenCLIP vectors. PostgreSQL uses HNSW cosine indexes; SQLite remains a local test/demo backend.
- **Hybrid matching** using OpenCLIP visual similarity, Gemini visible-image attributes, Sentence Transformers semantic similarity, geographic distance, time proximity, category compatibility, and conflicting/agreeing attributes. Optional Google Maps Geocoding resolves free-text locations when configured. Weights can be set with `MATCH_WEIGHTS`.
- **Private clues** in a separate `item_private_clues` table. They are excluded from public responses and protected by RLS.
- **Private photo storage** in a non-public Supabase Storage bucket, with user-folder policies and server-side file checks. If Storage is disabled, photos are analyzed in memory and not retained.
- **Rate limits**, validation, text normalization, transactions, audit events, idempotent report/match/notification handling, and explicit error responses.
- **Human-only recovery**: AI evaluations never approve ownership; only an authenticated Supabase admin can move a case through human review and mark it recovered.
- **Analytics and dashboards** read live API/database data. Admin views require the Supabase `app_metadata.role=admin` claim.

See [docs/DEPLOYMENT_SECURITY.md](docs/DEPLOYMENT_SECURITY.md) for deployment configuration, security behavior, and limitations; [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the architecture.

## Configure Supabase

1. Create a Supabase project and enable Email/Password authentication.
2. Apply [`supabase/schema.sql`](supabase/schema.sql) in the Supabase SQL editor. This creates vector indexes, RLS policies, and a private `item-photos` bucket.
3. Configure an administrator by setting `app_metadata.role` to `admin` for the intended Supabase user using the Supabase admin console/server-side admin API. Do not use editable `user_metadata` for roles.
4. Copy `backend/.env.example` to `backend/.env`; set the Supabase project URL, anon key, PostgreSQL connection string, Gemini key, and SMTP/Redis settings as needed. `GOOGLE_MAPS_API_KEY` is optional and enables report-location geocoding.
5. In Google Cloud Console, create a **Web application** OAuth client and add your local and production app URLs as authorized JavaScript origins. In Supabase **Authentication → Providers → Google**, enable Google and configure that OAuth client ID and client secret. Copy `frontend/.env.example` to `frontend/.env`; set `VITE_GOOGLE_CLIENT_ID` to the Google client ID (public) and `VITE_MAPTILER_API_KEY` to your origin-restricted MapTiler public token.

For email confirmations, set Supabase **Authentication → URL Configuration → Site URL** to `http://localhost:5173` for local development and add `http://localhost:5173/**` to the allowed redirect URLs. Set the deployed HTTPS origin as the Site URL in production. The frontend consumes the returned session fragment, removes tokens from the address bar, and verifies the session through the backend.

```env
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=<server-side auth client key>
SUPABASE_RLS_ENABLED=true
SUPABASE_STORAGE_ENABLED=true
DATABASE_URL=postgresql+psycopg://...
GEMINI_API_KEY=...
GOOGLE_MAPS_API_KEY=...
REDIS_URL=redis://...
```

The Supabase anon key is used only by the backend here; **never put `GEMINI_API_KEY`, `GOOGLE_MAPS_API_KEY`, a Redis URL, database credentials, or a Supabase service-role key in frontend code**. A MapTiler public token is intentionally used by the browser to load map tiles, so it is visible in the built JavaScript; restrict its allowed origins and usage in MapTiler rather than using an unrestricted private token. When configured, Gemini receives uploaded item images and Google Maps receives report location text for geocoding. Disclose these transfers to users and avoid precise or sensitive locations unless needed.

Google sign-in uses Google's Identity Services button to obtain an ID token, then the backend exchanges it with Supabase Auth. The Google client ID is public browser configuration; keep the Google client secret in Supabase's provider settings only. Google sign-in is unavailable until `VITE_GOOGLE_CLIENT_ID` and the Supabase provider are configured.

The dashboard map fetches rounded, approximate match coordinates from an authenticated backend endpoint. If MapTiler is not configured or tile loading fails, the UI clearly falls back to a schematic. This map does not change match scoring; the backend still uses Haversine distance.

## Run locally

Backend (Python 3.11–3.13 recommended; AI model packages can be large):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8080
```

Frontend:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`; API health is at `http://localhost:8080/health`. Configure `VITE_API_URL` if the API is hosted elsewhere.

## Deploy on Render

Use the root [`render.yaml`](render.yaml) Blueprint to create the FastAPI API and static frontend. Apply [`supabase/schema.sql`](supabase/schema.sql) first, then set the Blueprint's `DATABASE_URL`, base `SUPABASE_URL` (without `/rest/v1`), `SUPABASE_ANON_KEY`, `GEMINI_API_KEY`, and `REDIS_URL` values in Render. After Render assigns service URLs, set the frontend `VITE_API_URL` to the API's HTTPS URL and backend `CORS_ORIGINS` to the frontend's HTTPS origin, then redeploy. Configure Google OAuth's allowed origin and Supabase Auth Site URL/redirect URLs to the deployed frontend URL. Keep all private values in Render environment settings, never in the repository. The free API service may spin down and the AI model dependencies may require a larger instance; verify `/health`, authentication, storage, and RLS before public use.

The landing page includes a guided college-library backpack demo. Demo reports and their illustrations are explicitly simulated and remain in memory; running analysis invokes the configured agent providers, and unavailable providers are shown as unavailable rather than replaced with fabricated results. Ownership questions/evaluation require Gemini. The final confirmation is a local demo-only human action and does not create or mark a real recovery. `DEMO_MODE_ENABLED` defaults to enabled with SQLite and disabled with PostgreSQL; keep it disabled in production unless intentionally exposing the sample walkthrough.

## Tests and matching evaluation

```powershell
cd backend
python -m pytest -q
```

The tests mock external Gemini, Supabase, SMTP, and model inference calls. They include independent agent tests, API/security tests, and positive/negative/ambiguous match cases. The benchmark reports precision, recall, and F1 on its synthetic labeled set while reporting ambiguous cases separately; these metrics are not a production guarantee.

## Important limitations

- Live Supabase, Gemini multimodal, Google Maps, SMTP, Redis, OpenCLIP model downloads, and PostgreSQL/pgvector were not available for this workspace validation. Provider calls are tested with mocks; configure real credentials/services before deployment.
- Without Redis, rate limiting is process-local and does not coordinate across multiple instances. Use Redis for multi-instance deployment.
- Model similarity and confidence tiers are ranking aids, not calibrated probabilities. Image recognition is OpenCLIP zero-shot similarity against the configured candidate label set, not a bespoke object detector.
- Google Maps currently geocodes report text to coordinates; geographic scoring uses Haversine distance and the UI map remains schematic. Route-distance calculation and interactive Google Maps visualization are not implemented.
- SMTP delivery is one synchronous send attempt performed off the event loop; production deployments should add a durable queue and provider-specific delivery receipts/retries.
- Supabase role assignment is an operator task. Registration never grants administrator privileges.
- Supabase Storage uploads are private to the report owner by default; cross-user image review requires an explicit reviewed policy.
