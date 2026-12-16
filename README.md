# ResearchPulse — Faculty Research Intelligence

A final-year project for faculty research-profile lookup, scholarly metrics, publication analytics, source synchronization, metric history, and search history.

## Core features
- Scopus Search publication lookup by author name and optional affiliation.
- Official Scopus Author Profile resolution is entitlement-gated and is not enabled for the current API key.
- VFSTR Authors directory imported from the official CSE faculty page, with verified source links, designation/research-area filters, sorting, pagination, and access to the existing faculty profile.
- Official faculty photos from the same VFSTR directory are shown on profiles; missing source photos fall back to initials.
- April 2026 Google Scholar/Scopus metrics imported from the supplied VFSTR CSE faculty spreadsheet and stored as a dated history snapshot.
- Separate Scopus and Google Scholar metrics.
- Citations, h-index and Google Scholar i10-index.
- Publication list and citation counts.
- Sync-now workflow and historical metric snapshots.
- Live Google Scholar synchronization for linked profiles through the SerpAPI provider adapter.
- Profile editing for local research interests and photo URLs, with official directory values retained as fallbacks.
- Forward monthly Scholar/Scopus tracking chart from the current month through the next 12-month window; months without captured data remain unavailable.
- Change detection between syncs.
- Search history with individual delete and clear-all.
- Native Windows React + FastAPI deployment; Docker is optional.

## Authentication
The workspace is protected by an expiring signed session token. The local development credentials are configured in `backend/.env` through `AUTH_USERNAME` and `AUTH_PASSWORD`; do not commit real production credentials or the local `AUTH_SECRET`. After starting the app, open `http://127.0.0.1:5173` and sign in. Sessions last for `AUTH_SESSION_HOURS` and can be ended with `Sign out`.

Run `powershell -ExecutionPolicy Bypass -File backend/scripts/backup_database.ps1` to create a timestamped SQLite backup in `backend/backups`. Backend requests are logged with method, path, status, and duration; production deployments should forward these logs to a central monitor.

## ResearchPulse AI Assistant
The authenticated workspace includes a floating ResearchPulse AI Assistant. Its `/api/v1/chat` endpoint uses the existing faculty and metric services for fixed, read-only retrieval; the model never receives database access or executes SQL. ResearchPulse answers cite verified directory, current-metric, or historical-snapshot records. Missing values are reported as unavailable. Chat history stays in the current browser session and is not written to the database.

The backend sends general questions and limited retrieved context to an OpenAI-compatible chat-completions API. The default provider is Google Gemini (`gemini-2.5-flash`). No key is included in the repository. To enable AI answers, add these environment variables to the **Render web service** (Render Dashboard → service → Environment) and redeploy:

```text
AI_API_KEY=<your Gemini API key>
AI_MODEL=gemini-2.5-flash
AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
```

If Render already has the previously documented `AI_MODEL=gemini-3.8-flash`, the backend maps that unsupported identifier to `gemini-2.5-flash`.

For another OpenAI-compatible provider, set `AI_API_KEY`, `AI_MODEL`, and `AI_BASE_URL` to that provider's values. Keep all credentials on the backend; do not add them to Vercel or `VITE_*` variables. With no AI key, database-backed ResearchPulse questions still use verified stored data, while general questions show a clear configuration message. Requests are authenticated using the existing session middleware and limited to 20 per minute per user.

**Local test:** run the backend with `AI_API_KEY` unset to test database-backed questions and configuration errors. To test general AI answers, set the three variables in `backend/.env`, restart the backend, sign in, and open the assistant. **Production deploy:** set the variables on Render and deploy the latest backend commit. The frontend needs no new environment variable: it uses the existing API URL configuration, so pushing the UI changes to the Vercel-connected branch triggers its normal build; otherwise run `vercel deploy --prod` from the linked frontend project.

## Data-source policy
Scopus Search results are publication records; their `dc:creator` field is not treated as a verified faculty identity, and Search-derived citation values are not official author-profile metrics. Official author resolution requires the appropriate Elsevier API entitlement. Google Scholar does not expose an equivalent public author-data API, so this project uses a provider adapter for a linked public Scholar profile rather than claiming direct official API access.

The VFSTR CSE directory is imported from the official university page: https://vignan.ac.in/departments/deptpeople.php?deptid=sch3_dept1&school=sch3&deptnm=CSE. The refresh reads the current faculty cards, links them to ResearchPulse faculty records, and preserves missing research interests as unavailable. It does not infer Scopus IDs, Scholar URLs, or metrics; provider identifiers remain unavailable until independently verified. A successful refresh marks the current roster while retaining previously seen records and their history; a failed or partial refresh does not deactivate existing records.

The supplied “VFSTR DEEMED TO BE UNIVERSITY CSE Department Faculty H-index April 2026” spreadsheet is the source for the April 2026 Scholar/Scopus metric snapshot. It is fetched from its supplied Google Sheets export URL; embedded profile hyperlink targets are read from the workbook export. Spreadsheet rows are matched to the official roster only by unique normalized exact names or exact token-set order variants; fuzzy/ambiguous rows remain unmatched and are included in a persisted import report. The initial mapping imported 39 of 94 sheet rows; 7 were ambiguous, and 48 other rows remain unmatched, of which 42 have fuzzy suggestions for manual review and 6 have none. Spreadsheet status is preserved, blank metric cells remain unavailable rather than zero, and the snapshot is dated `2026-04`, not live. Supplied Scopus Author IDs are extracted from the spreadsheet URLs; the unauthorized Scopus Author Search endpoint is not called.

For live Google Scholar metrics, set `SERPAPI_API_KEY` in `backend/.env` and keep `SCHOLAR_ENABLED=true`, then restart the backend. Only records with verified linked Scholar URLs or Scopus Author IDs are eligible for those providers. Successful values are stored separately from the April 2026 historical dataset; failed or incomplete provider responses retain prior live values and record a per-source status.

## Scheduled synchronization on Render
Production scheduling uses the Render Cron service defined in `render-cron.yaml`, which calls the protected `/api/v1/sync/scheduled` endpoint every six hours. Create/update that Cron service from the Blueprint file, set the same secret `SCHEDULER_SECRET` on both the web service and Cron service, and leave `SYNC_SCHEDULER_ENABLED=false` on the web service. The endpoint refreshes the official roster, links current roster records to faculty profiles, and synchronizes only those current profiles. The Cron service reports run counts; per-profile provider errors and skipped unlinked sources remain visible in Operations. The in-process sync loop is disabled by default.

## Research value
The project can compare source metrics, visualize changes over time, and maintain an auditable history of when values were captured.
