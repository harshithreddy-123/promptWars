# Cloud Run deployment

Cloud Run's local filesystem is ephemeral; use Supabase PostgreSQL/pgvector, Redis, and Supabase Storage for deployed data. Apply `supabase/schema.sql` before starting the API.

Build the frontend with `cd frontend; npm ci; npm run build` and host the generated static assets (or configure a reverse proxy). Set `VITE_API_URL` to the HTTPS backend URL at build time. For Google sign-in, set `VITE_GOOGLE_CLIENT_ID` to the public Web OAuth client ID and configure the matching client ID/secret in Supabase Auth; authorize the deployed frontend origin in Google Cloud. If MapTiler is enabled, set `VITE_MAPTILER_API_KEY` at build time to a public token restricted to the deployed origin. Set `CORS_ORIGINS` to the exact frontend origin.

Deploy the backend:

```powershell
gcloud run deploy casefile-api --source backend --region asia-south1 --allow-unauthenticated
```

The service may be publicly reachable for health/landing data, but all account, report-write, match, verification, notification, and admin APIs enforce bearer authentication and role checks in FastAPI. Use HTTPS and configure secrets, not source files:

```powershell
gcloud run services update casefile-api --region asia-south1 `
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest,GOOGLE_MAPS_API_KEY=google-maps-api-key:latest,SUPABASE_ANON_KEY=supabase-anon-key:latest,DATABASE_URL=database-url:latest,SMTP_PASSWORD=smtp-password:latest
```

Also configure `SUPABASE_URL`, `SUPABASE_RLS_ENABLED=true`, `SUPABASE_STORAGE_ENABLED=true`, `REDIS_URL`, `CORS_ORIGINS`, SMTP host/port/from/username, and matching weights through the deployment environment. `GOOGLE_MAPS_API_KEY` is optional; omit it if the Maps Geocoding API is not enabled. Do not set a service-role key in the browser or expose Gemini/Maps credentials to Vite. Provision admins via Supabase `app_metadata.role=admin`.

Use a Cloud Run concurrency/memory profile appropriate for first-load OpenCLIP and Sentence Transformer model initialization. Keep model/provider timeouts, secrets, Redis, and database connection limits in view. Verify `/health`, authenticated endpoints, private Storage policies, and database RLS against staging before directing users to the service.

Production deployment remains incomplete until live PostgreSQL/RLS/storage, authentication confirmation/refresh, and external provider behavior have passed staging tests.
