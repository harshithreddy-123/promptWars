# Feature Status

**Validation snapshot:** 47 backend tests pass using Python 3.13. The frontend production build succeeds with a Tailwind content-configuration warning. Browser checks verified cinematic intro timing, skip/enter, reduced-motion behavior, and landing-page overflow at tested 360 px and 375 px widths. AI, Supabase, PostgreSQL, Google Maps, SMTP, Redis, and live Google sign-in were not tested.

| Feature | Status | Notes |
|---|---|---|
| Landing, authentication, user dashboard | Implemented | Supabase Auth sign-up/sign-in/refresh/sign-out; email confirmation is surfaced |
| Cinematic intro and CASEFILE visual identity | Implemented | Five staged scenes, skip/enter, optional user-activated room tone, reduced-motion support; landing mobile overflow checked |
| Lost/found reports | Implemented | Authenticated ownership, validation, duplicate fingerprints, transaction with match records |
| Public item details | Implemented | Only allowlisted public fields; private clues, owner ID, vectors, and storage paths omitted |
| Image Intelligence | Implemented, provider-dependent | OpenCLIP 512-D image vectors, fixed-label zero-shot similarity, color/shape attributes; models load on first use |
| Gemini multimodal image analysis | Implemented, provider-dependent | Optional Gemini visual-attribute reasoning is combined with OpenCLIP; unavailable/error status is explicit |
| Description Intelligence | Implemented, provider-dependent | Gemini structured extraction plus Sentence Transformer 384-D embeddings; invalid extraction is marked partial |
| Hybrid matching | Implemented | Weighted visual/text/location/time/category signals; coordinate distance, distinguishing attributes, explainable reasons/conflicts, qualitative confidence and ambiguity |
| pgvector search | Implemented, deployment-dependent | PostgreSQL nearest-vector retrieval and HNSW indexes in supplied schema; SQLite fallback is not production vector search |
| Google Maps Platform | Partial, optional | Server-side Geocoding API enriches free-text locations when configured; results cache in-process for 24 hours; distance remains Haversine |
| MapTiler visualization | Implemented, optional | MapLibre renders interactive tiles from a restricted public MapTiler token and authenticated approximate match coordinates; schematic fallback if unavailable |
| Ownership questions/evaluation | Implemented, reviewer-operated | Gemini questions/evidence evaluation use private clues; admin-only API; never auto-approves ownership |
| Notifications | Implemented, provider-dependent | Unique recipient/match/channel records, SMTP attempt, duplicate suppression and status; no durable retries or delivery receipts |
| Recovery coordination | Implemented | Persistent state machine, actor/history/audit records, admin-only status changes, evaluated evidence and human confirmation required |
| Supabase authentication | Implemented, configuration required | Supabase Auth REST calls; admin comes from server-controlled `app_metadata.role` |
| Google sign-in | Implemented, configuration required | Google Identity Services ID token is exchanged server-side with Supabase Auth; set `VITE_GOOGLE_CLIENT_ID` and enable the Google provider in Supabase |
| PostgreSQL RLS | Implemented in schema, deployment validation pending | Backend sets transaction-local authenticated role/claims; actual grants/role permissions must be tested in Supabase |
| Private image storage | Implemented, optional | Private Supabase bucket and owner policies; format, decoded image, 5 MB and 20 MP checks |
| Rate limiting | Implemented | Auth/report/image/verification/demo limits; Redis shared limiter when configured, process-local fallback is not multi-instance |
| Audit logging | Implemented | Report, image, verification, notification, and recovery events; private text is excluded |
| Frontend matching, reporting, image upload | Implemented | Live API data, preview/drag-drop, loading/error/empty states, responsive presentation |
| Guided college-library backpack demo | Implemented, provider-dependent | Simulated reports and generated illustrations; real configured agents; explicit unavailable states; private demo verification; local-only human decision; reset; no database persistence |
| Admin and analytics dashboards | Implemented | Protected API data; admin account provisioning is an operator task |
| Backend automated tests | Implemented | 47 tests: independent agents, multimodal request path, API/auth/security behavior including Google ID-token endpoint validation, Maps geocoding/cache, authorized approximate-map endpoint, integration workflow, demo non-persistence/provider failures, synthetic match metrics |
| Frontend automated tests | Missing | Production build only; no component/browser interaction suite |
| List pagination and AI provider-result caching | Missing | Item/match lists are unpaginated; repeated descriptions/images can repeat embedding and Gemini work; only successful Maps geocodes are cached |
| Real service integration tests | Missing | No live credentials/services in this workspace |
| PostgreSQL migrations | Missing | Apply `supabase/schema.sql`; migrations and upgrade automation remain future work |
| Image malware scanning/EXIF stripping | Missing | Uploaded original bytes are retained when private storage is enabled |
| Claimant self-serve verification | Missing | Current question/answer interface is operated by an authenticated reviewer |
| Durable notification queue/retries | Missing | SMTP send is synchronous off the event loop; no delivery receipt |

Similarity scores and confidence tiers are ranking aids, not calibrated probabilities. OpenCLIP uses a fixed item-label vocabulary rather than a custom object detector. See [docs/DEPLOYMENT_SECURITY.md](docs/DEPLOYMENT_SECURITY.md) for deployment requirements and limitations.
