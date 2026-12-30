# VaultSearch PDF + Voice — v0.5

A functional, private local enterprise knowledge application, extending the tested VaultSearch v0.1 retrieval engine. No Groq, OpenAI, Ollama, generative LLM or cloud inference. An optional, locally installed non-generative embedding encoder can improve retrieval. Every answer is a deterministic extraction from an approved, locally indexed source. This is a retrieval engine, not a generative LLM/RAG chatbot.

## Start on Windows

1. Extract the archive to a new folder. v0.3 uses the authenticated database schema and a local vector index; keep the v0.1 archive/data separate.
2. Install [Python 3.12](https://www.python.org/downloads/) if needed.
3. Double-click **Setup-Windows.cmd**. On the first run it installs Python dependencies and creates fictional documents and three randomly generated demo account passwords. Record those passwords privately before closing the window. Existing accounts are not reset. No API key is required.
4. Double-click **Start-VaultSearch.cmd**.
5. Open **http://127.0.0.1:8000** on your laptop and sign in.

The generated accounts are:

| Account | Role | Content groups |
|--|--|--|
| admin | administrator | employee |
| employee | employee | employee |
| finance | employee | employee, finance |

The admin can administer documents/accounts without automatically gaining permission to read finance-only content. Never use real company data with the demo.

PowerShell alternative:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend.app.cli demo
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Use the login screen's credentials from the setup output. For a forgotten demo password:
```powershell
.\.venv\Scripts\python.exe -m backend.app.cli reset-password admin
```
This prompts for a new password without exposing it in the shell command. It revokes existing sessions. Do not send passwords in chat.

## Application features

### Employee workspace
- Search across authorized document sources and departments; filter by file type.
- Rank candidates using SQLite FTS5 BM25 and pure-Python TF-IDF cosine/rank fusion. Conservative sentence/record matching returns exact evidence or insufficient evidence.
- See source title, filename, page/line/sheet/section, active version, and authorized source preview/download.
- View permitted knowledge library and supply useful/not-useful feedback. No ungrounded generative answer or private query logging.

### Admin workspace
- Dashboard with live counts of active documents, indexed chunks, users, ingestion queue, failures, feedback and source types.
- Upload PDF with extractable text, DOCX, XLSX, TXT, MD, and CSV; assign stable source key, department and permitted groups. Maximum demo file size: 20 MiB, with bounded parser limits.
- Persistent queue, single local background worker and status polling. Source publication is transactional; duplicate material is not re-indexed, changed content becomes a new version. A failed replacement retains the previous working version. A permission change during indexing invalidates stale pending publication.
- Register new versions, inspect metadata history, retire documents and update group grants.
- Create groups/users, update roles and active status, manage memberships, reset passwords and revoke sessions.
- Audit login, administration, indexing, search/preview/download and feedback events. Search text and document contents are not stored in the audit log.

### Local identity and access
Passwords are salted and hashed with scrypt. Opaque random session tokens are hashed in SQLite; the local browser receives an HttpOnly, SameSite=Strict cookie. Write endpoints require a session-specific CSRF header. Origin/host/loopback checks, no-store cache headers and a restrictive Content Security Policy are enabled. Login throttles five failed attempts per username for a five-minute window.

An authorized document access group is checked on search, view, feedback and download; changing account groups revokes the user's existing sessions. A document administrator's role does not bypass content authorization. The UI renders returned source text as text, not executable HTML.

## Offline multi-source ingestion

Web uploads use the admin dashboard. Approved folder and database connectors are **trusted local operator CLI** functions (not arbitrary browser-provided filesystem paths). Stop the local app before running bulk CLI imports so its single worker does not race with a second operator worker.

```powershell
.\.venv\Scripts\python.exe -m backend.app.cli sync-folder "C:\approved\knowledge" --source hr-folder --department HR --group employee
```
This walks only the explicitly selected root, ignores symlinked/out-of-root files, accepts supported extensions and indexes stable per-source relative-path keys. Run it again to refresh content; deleted source files are not automatically retired in this release. Use the admin console to retire stale records. Each invocation is capped to 200 files.

```powershell
.\.venv\Scripts\python.exe -m backend.app.cli import-sqlite-view "C:\approved\catalog.db" approved_view --source catalogue --department Operations --group employee
```
Create the approved SQLite view using reviewed SQL outside VaultSearch. The importer opens the selected database read-only and imports only the named view (not arbitrary SQL/table); it snapshots at most 10,000 rows into a private CSV source with row references. **Verify that every row and field in the view is authorized for the assigned group.** This is a curated snapshot connector, not automatic per-row source permission synchronization or live SQL generation. Reimport to refresh and retire stale views manually.

## Architecture and runtime

```text
Browser (responsive local HTML/CSS/JS)
  -> local FastAPI API + session/CSRF validation
  -> role/group authorization
  -> SQLite FTS5 + TF-IDF ranking
  -> evidence cards and authorized original download

Admin upload / approved CLI source
  -> bounded file storage (immutable generated filename)
  -> SQLite durable jobs
  -> local worker / parse / chunk / transaction
  -> active version + access groups + FTS index
```

No JavaScript CDN or fonts loaded from the internet. The application runs offline after installation; the initial dependencies must be downloaded from an approved source. Bundle verified wheels in an organization mirror for air-gapped deployment. The frontend uses local standards-based JavaScript, HTML and CSS so this bundle needs no Node installation, build service or external runtime packages.

API docs: http://127.0.0.1:8000/docs. Admin-only endpoints require the authenticated admin role and CSRF headers for changes. The cookie/session workflow is handled automatically by the frontend.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The 30 automated integration/security/worker tests cover sign-in, source access isolation, admin routes, CSRF, direct downloads, ranking, abstention, filtering, upload, duplicate/version replacement, stale pending-job ACL protection, retirement, malformed-file rollback, user revocation, password hashes, folder sync, and read-only SQLite view import. A real local worker is exercised. JavaScript is syntax-checked. Browser-based interactive UI rendering is not verified in this isolated build environment. See TEST_REPORT.txt for the executed checks; the temporary test credentials exist only in tests.

## Storage & recovery

By default, the runtime creates private `data/vaultsearch.db` and `data/files/`. Set VAULTSEARCH_DATA_DIR before starting the server to select a separate existing approved storage location. It contains indexed document text, user password hashes, session metadata, originals and job records. Never commit it, email it, or store it unencrypted outside company-approved storage. The delivered ZIP contains no populated database, runtime secrets or actual company data.

For a safe operator backup, stop the server and copy the entire data directory as a unit to a protected encrypted backup location. Verify restore in an isolated folder; do not overwrite the live data. Invalidate sessions on restoration using a reviewed operator procedure. Enterprise-grade keys, retention, file scanner and disaster recovery are separate rollout requirements.

## Production boundary

This is a feature-complete **local development release for the current milestone**, not a certified enterprise deployment, security audit or complete data center production installation. It deliberately binds to 127.0.0.1 and rejects non-loopback clients. Do not expose the server to an internet interface. No real organization secrets should be used yet. Before migration into a data center:
- replace local account management with approved SSO/OIDC and group claims; configure TLS, reverse proxy, network policies and secret management.
- isolate parsing workers and malware scanning, enforce proxy request-body limits, protect shared disk/index metadata and restrict egress.
- enforce source-native permissions including row/field policies, incremental delete reconciliation, revocations and reliable synchronization.
- benchmark and design PostgreSQL/OpenSearch migration, multi-instance queue coordination, separate per-security-domain search statistics where needed, encryption, verified backup/restore, operational observability and formal security review.
- measure retrieval precision/recall, no-answer quality, latency, accessibility and permissions using organization-approved fixtures. Lexical retrieval cannot understand every paraphrase or reliably establish entitlement from complex rules; inspect cited context.

Current project handbook: the VaultSearch complete implementation handbook previously provided in ChatGPT. Use it for the production roadmap and next milestones.

## v0.3 — PDF vector retrieval and offline voice

1. Use Setup-Windows.cmd once and Start-VaultSearch.cmd. The small English Vosk speech model is bundled in the ZIP, so after dependencies are installed, microphone recognition works offline. If the model folder is missing, run Setup-Voice-Windows.cmd to restore it from the official source.
2. Sign in as admin. From the search screen choose **Upload PDF**, select the file, enter a title and access groups, then choose **Upload, index & ask**. The PDF is queued, split into page-cited chunks, and persisted in embedded Qdrant. Once complete, the document selector opens on that PDF when your account has access.
3. Type a question and search, or click **Record question**, allow microphone access, speak and stop recording. The audio is captured in the browser, converted to 16 kHz mono WAV, and sent only to the local FastAPI process. Vosk transcribes it locally; you can correct the transcript before searching.
4. Click **Read answer** or enable automatic readout. Windows uses the installed offline Windows speech voice; Linux uses installed espeak or Flite where available. Audio is generated locally and returned as WAV. Voice is not uploaded to a third-party service. An installed Windows voice and working microphone permission are required; these Windows-specific physical devices were not available in the build environment.
5. For scanned/image-only PDFs, install Tesseract locally and make it available on PATH, or define VAULT_TESSERACT with its full local executable path. See https://tesseract-ocr.github.io/tessdoc/Installation.html. The application rasterizes scanned pages locally using PDFium and applies OCR, preserving page locators. Very large, corrupted, password-encrypted, low-quality or unsupported documents can fail; the 20 MiB/500-page prototype limits still apply.

Qdrant is an actual persistent embedded vector database under data/vectors. It stores each chunk's text, document/version IDs, location and sparse lexical vector, using hashed words and character n-grams. It queries only active SQL-authorized chunk IDs and merges vector search with SQLite BM25 and lexical reranking. These **model-free sparse vectors are lexical**, not generative or pretrained semantic embeddings. Exact passage extraction intentionally refuses unsupported questions. A local semantic encoder could be added later without an LLM. Existing document text can be reindexed using:

```powershell
.\.venv\Scripts\python.exe -m backend.app.cli rebuild-vectors
```

Run this only when the server is stopped. Startup reconciles active SQL chunks with Qdrant. Failed/inactive versions cannot be returned by search; old Qdrant vectors are removed on reconciliation. Embedded Qdrant is single-process development storage, not a scalable enterprise cluster. Protect and back up the Qdrant directory just like source files.

Voice recognition uses the included English US Vosk model, not a generative LLM. For an optional alternate language, download an approved compatible Vosk model from https://alphacephei.com/vosk/models, extract it offline, and set VAULT_VOSK_MODEL to its folder before starting the server. Recognition quality differs by accent and language; Windows output language depends on installed local voices. No browser Web Speech API is used, and raw recording audio is not saved by the app.

The 30 automated tests include real PDF search with a stored Qdrant vector, source selection, deletion and reconciliation, real local spoken WAV generation, real Vosk transcription of a synthetic recording, voice authentication, and malformed audio validation. The scanned PDF OCR path was separately checked with a synthetic image-only PDF. All v0.2 permissions tests ran again. The application is still a local development release; production isolation, approved source data and security review are required.


## v0.4 — local semantic search and smart PDF intelligence

Optional semantic search setup, page/table/row citations, extractive document analysis, source highlights and side-by-side document comparison are described in [the v0.4 feature guide](docs/SEMANTIC_AND_PDF.md). The hosted demo uses the model-free retrieval path unless a local semantic encoder is explicitly provisioned; the private deployment supports the optional encoder.

## v0.5 — coherent multi-passage answers

The new [evidence-grounded answer composer](docs/ANSWER_COMPOSER.md) assembles compatible source facts into readable sentences, covers distinct subquestions, includes anchored context, and preserves precise citations. The original supporting passages remain available in an expandable section. No generative LLM is used.

### Disposable hosted demonstration credentials

A fresh Render demo normally requires a 16–128 character administrator secret supplied via `VAULTSEARCH_ADMIN_PASSWORD`. For a disposable demo with synthetic, non-confidential data only, an operator can explicitly set `VAULTSEARCH_DEMO_SHORT_ADMIN_PASSWORD=1` to permit an initial 8–128 character secret. This is not enabled by default, does not change local or private deployment password rules, and does not relax password requirements for new users or password resets. Never commit the actual credential. Before using real organizational data, remove the demo opt-in and reset the administrator password to a strong unique secret. Free Render storage is temporary and may be erased on deploy or restart.
