# CareerLensAI

CareerLensAI is a private, document-grounded career intelligence workspace. The default frontend is an interactive mock using synthetic documents and answers. An opt-in live mode connects Supabase Auth, the FastAPI backend, private S3-compatible storage, PostgreSQL and OpenAI.

The frontend links to this repository's source code and identifies its AGPL-3.0 license. A production deployment must link to the exact corresponding source version using a release tag or commit permalink, not a moving branch link.

## Bootstrap the application

Run the bootstrap from the repository root using Bash. It works with Linux/macOS Bash, Git Bash, and WSL where the required tools are available. It does not install operating-system packages or provision cloud resources.

Run `bash scripts/setup.sh --help` to see the available options.

For the mock UI, install Node.js 20.9 or newer and Corepack (or the repository-pinned pnpm version), then run:

```bash
bash scripts/setup.sh --mock
```

This installs frontend dependencies with the frozen lockfile and serves mock mode at `http://localhost:3000`. No provider credentials are needed. Press Ctrl-C to stop the dev server.

For live mode, install Docker Engine with the Compose plugin, Python 3.12 and uv, then run:

```bash
bash scripts/setup.sh --live
```

The script copies `compose.env.example` and `backend/.env.example` only when the corresponding files are missing. It reports missing or template values by key name and never prints configuration values. Edit the local files with credentials and endpoints from the already provisioned services, then rerun. The script installs the locked backend dependencies and prompts before applying migrations. Only an explicit `yes` runs `alembic upgrade head`; otherwise migrations are skipped, and the existing database must already have the current schema. Compose starts only after that decision and reports both service health states. These checks only confirm the frontend HTTP response and the API `/healthz` response. API health does not probe PostgreSQL, verify the Alembic schema revision, or contact Auth, Storage, or OpenAI; run migrations separately and use the provider/live integration checks to confirm those dependencies.

The normal app URL is `http://localhost:3000`; stop the stack with:

```bash
docker compose --env-file compose.env down
```

Kiri is optional. When its Docker context is configured, start with `bash scripts/setup.sh --live --context kiri`; the app is also available at `http://careerlens.kiri.local`, and the script prints the matching `docker --context kiri compose ... down` command. Docker Compose keeps FastAPI private on the internal network.

To create missing templates and validate configuration without checking Docker, installing dependencies or running migrations:

```bash
bash scripts/setup.sh --live --validate-only
```

## Manual Supabase provisioning

The bootstrap reuses existing infrastructure; it does not create cloud resources. Before live setup, complete these steps in Supabase/OpenAI.

### PostgreSQL roles

Create a dedicated runtime login role before applying migrations. In the Supabase SQL editor, use the project administrator or another role authorized to create roles. Replace the password placeholder with a unique generated secret; do not commit it or paste it into chat:

```sql
CREATE ROLE careerlens_runtime
  LOGIN PASSWORD '<GENERATED_RUNTIME_PASSWORD>'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
GRANT CONNECT ON DATABASE postgres TO careerlens_runtime;
```

If the role already exists, use `ALTER ROLE careerlens_runtime LOGIN PASSWORD '<GENERATED_RUNTIME_PASSWORD>';` to set its login password. Keep it least-privileged: the application role does not need ownership, role-creation or database-creation privileges. Migration `0005_runtime_access_all_tables` grants it `USAGE` on `public`, CRUD on the six application tables, and an idempotent RLS policy. Run migrations through a separate schema-owner/admin role that can grant those privileges and create policies; never use the runtime credential as the migration credential.

Use the database host and port shown in the Supabase connection settings. URL-encode reserved characters in both passwords. These are mapping examples; replace every placeholder locally:

```dotenv
DATABASE_URL=postgresql+psycopg://careerlens_runtime:<URL_ENCODED_RUNTIME_PASSWORD>@<DATABASE_HOST>:<DATABASE_PORT>/postgres?sslmode=require
MIGRATION_DATABASE_URL=postgresql+psycopg://<MIGRATION_ROLE>:<URL_ENCODED_MIGRATION_PASSWORD>@<DATABASE_HOST>:<DATABASE_PORT>/postgres?sslmode=require
```

### Auth, Storage and model settings

Register an Auth user for manual sign-in; the bootstrap does not create users. Create a private S3-compatible Storage bucket and access keys, and keep bucket versioning disabled for this release. Copy the project values into the local files using this mapping:

```dotenv
# compose.env: public browser configuration
NEXT_PUBLIC_SUPABASE_URL=https://<PROJECT_REF>.supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<SUPABASE_PUBLISHABLE_KEY>

# backend/.env: server-only settings
AUTH_ISSUER_URL=https://<PROJECT_REF>.supabase.co/auth/v1
AUTH_JWKS_URL=https://<PROJECT_REF>.supabase.co/auth/v1/.well-known/jwks.json
AUTH_AUDIENCE=authenticated
S3_ENDPOINT_URL=https://<PROJECT_REF>.supabase.co/storage/v1/s3
S3_PUBLIC_ENDPOINT_URL=
S3_REGION=<SUPABASE_S3_REGION>
S3_ADDRESSING_STYLE=path
S3_BUCKET=<PRIVATE_BUCKET_NAME>
S3_ACCESS_KEY_ID=<SUPABASE_S3_ACCESS_KEY>
S3_SECRET_ACCESS_KEY=<SUPABASE_S3_SECRET_KEY>
OPENAI_API_KEY=<OPENAI_API_KEY>
OPENAI_MODEL=gpt-6-luna
```

Use the S3 region supplied for the Supabase project, not the template value `local`. `S3_PUBLIC_ENDPOINT_URL` is optional: leave it unset or empty when `S3_ENDPOINT_URL` is also reachable by the browser. The backend uses `S3_ENDPOINT_URL` as the presigning endpoint fallback. If the browser needs a different reachable URL, configure `S3_PUBLIC_ENDPOINT_URL` with that `https://` endpoint; a localhost value is rejected for this Cloud setup. Keep all backend credentials in `backend/.env`; the public Supabase values in `compose.env` are passed only as frontend build arguments.

Backend credentials are loaded from `backend/.env` when the API container starts; its migration URL is cleared, and migrations never run during application startup.

## Run the live app with Docker Compose

The bootstrap above is the recommended startup path. For manual operation, use an existing configured `compose.env` and `backend/.env`:

From the repository root in PowerShell:

```powershell
docker compose --env-file compose.env up --build -d
docker compose --env-file compose.env ps

# Optional: select the Kiri runtime explicitly
docker --context kiri compose --env-file compose.env up --build -d
```

Open [http://localhost:3000](http://localhost:3000) in any Docker environment, or [http://careerlens.kiri.local](http://careerlens.kiri.local) when using Kiri's local domain routing. The Kiri labels are optional metadata; localhost remains available. FastAPI listens only on the Compose network at `backend:8000`; it has no published port, exposed port metadata, or Kiri domain label. To stop the stack, run `docker compose --env-file compose.env down` (or `docker --context kiri compose --env-file compose.env down` for Kiri). Apply schema changes separately from `backend/` with `uv run alembic upgrade head` using the configured migration credentials. Run the authenticated browser suite against these containers with `.\scripts\run-live-e2e.ps1 -BaseUrl http://127.0.0.1:3000`; use `.\scripts\run-live-e2e.ps1 -BaseUrl http://careerlens.kiri.local` to exercise Kiri routing. It uses test-account values from the root `.env.local` and does not start another server.

## Run the live backend locally

Requirements: Python 3.12, uv, a configured Supabase project with PostgreSQL and private S3-compatible Storage, and an OpenAI API key.

Configure `backend/.env` from `backend/.env.example`. Provision the runtime PostgreSQL role before applying migrations: it must be a login role with database access, and the separate migration role must be able to grant that role schema/table access and create policies. Set `DATABASE_URL` to the runtime role and `MIGRATION_DATABASE_URL` to the schema-owner role for Alembic. Migration `0005_runtime_access_all_tables` grants CRUD on all six application tables and adds an idempotent backend-role RLS policy without replacing manually configured Supabase policies. These policies permit the backend role to access rows; SQL owner filters remain the user-isolation boundary. Keep both credentials private and separate. Configure Auth issuer/JWKS URLs, private bucket and S3 endpoint, and the approved OpenAI model. Do not commit environment files or put credentials in command history.

The supported v0.1 storage target is Supabase Storage through its S3 endpoint, with the configured file bucket's `versioning_status` kept `DISABLED`. Run `uv run python scripts/verify_live_providers.py` to check the bucket setting and confirm that a synthetic object is inaccessible after deletion. Supabase documents `DISABLED` as the default; versioning can be enabled through its client libraries, while key-only deletes can retain prior versions when it is enabled. Do not enable versioning on the application bucket. Versioned S3 support remains a future production requirement: before using a versioned bucket, deletion must permanently remove each object version and delete marker and retain retryable cleanup state. See [Supabase object versioning](https://supabase.com/docs/guides/storage/buckets/object-versioning) and [S3 compatibility](https://supabase.com/docs/guides/storage/s3/compatibility).

Start FastAPI in a backend PowerShell terminal:

```powershell
cd backend
uv sync --locked
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Add the configured values to .env locally.
uv run alembic upgrade head
uv run alembic check
uv run uvicorn app.main:app --reload
```

On Windows, keep `--reload`: Uvicorn's reload subprocess selects `SelectorEventLoop`, which async psycopg 3 requires. Alembic uses a synchronous SQLAlchemy engine and psycopg 3, so migration execution does not depend on an asyncio event loop. Linux and Docker can use their normal Uvicorn command.

## Use the authenticated live frontend

Configure the public Supabase project URL and publishable key as `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` in the repository-root `.env.local`. These are browser configuration values; keep server credentials in `backend/.env`. The Next.js proxy defaults to `http://127.0.0.1:8000` in development. Set server-only `CAREERLENS_API_URL` if the API uses another URL.

Start a second PowerShell terminal from the repository root:

```powershell
$env:NEXT_PUBLIC_WORKSPACE_MODE = "live"
corepack pnpm dev
```

Open [http://localhost:3000](http://localhost:3000) and sign in. Every request carries the Supabase access token through the same-origin Next.js proxy. The backend verifies ownership, validates the current ready resume and selected ready job descriptions on every turn, and saves an immutable source-version snapshot with the answer and citations.

The backend supports authenticated source upload, processing, listing, preview and deletion, plus persisted conversations and grounded turns. A failed inactive resume replacement can be removed by version while preserving the ready resume and conversation history; whole-source removal remains a separate operation. Each turn accepts up to 40 selected job descriptions, and only one inference turn may be active per conversation. PDF uploads are bounded and privately stored; model output uses a validated structured response. The backend checks model excerpts against selectable page text using pypdf and labels misses or image-only pages unverified. This check validates excerpt provenance, not whether the excerpt semantically supports a claim. Document-specific text must include current-turn evidence references; general advice can be identified as general guidance. JWKS outages return retryable HTTP 503 while invalid tokens remain HTTP 401.

## Verify providers and run the authenticated browser workflow

From `backend/`, run the optional live provider check after local configuration. It performs a PostgreSQL runtime-role write/read/rollback, a temporary private-storage put/get/presign/delete, and native processing of the checked-in synthetic resume. Its output contains status, model, latency and page count only.

```powershell
uv run --locked python -m scripts.verify_live_providers
```

For the full browser workflow, keep FastAPI running and use a dedicated empty Supabase test account. From the repository root run:

```powershell
.\scripts\run-live-e2e.ps1
```

The script starts an isolated frontend on an available loopback port with its own per-run Next build directory, so it can run beside an existing local Next dev server without taking it over. It verifies that an unauthenticated workspace request reaches FastAPI before testing sign-in. It reads optional `TU_USERNAME` and `TU_PASSWORD` values from the root `.env.local` for the Playwright runner; `TU_USERNAME` must be the email registered in the same Supabase project as the configured public URL and key. If either variable is missing, it prompts for the email and securely prompts for the password. These values are masked from the Next.js process and are not included in browser bundles or test output. The test signs in, uploads synthetic PDFs, checks structured answers and citations, changes selected sources, replaces the active resume, and removes created source objects. Its output reports per-turn model, provider and browser latency, and available token counts without printing document text or signed preview URLs. Sanitized proxy request/response diagnostics are saved to `test-results/live-proxy-diagnostics.log`. Use only an empty test workspace: existing sources cause the test to skip so it cannot alter existing documents. The test conversation remains in that test account's history.

Live tests disable Playwright traces, screenshots and video. Do not paste credentials into chat or commit local environment files.

## Run the synthetic AI evaluation

Set `OPENAI_API_KEY` and `OPENAI_MODEL=gpt-6-luna` in `backend/.env`. From `backend/`:

```powershell
uv run --locked python -m scripts.evaluate_ai --output evaluation-results.local.json
```

This opt-in run sends four synthetic PDFs for extraction and makes six answer requests using the existing app services. It uses scratch SQLite and in-memory storage. It requires no running app, Supabase account, or S3 credentials. The output file contains the synthetic questions, full answers, deterministic check failures, latency, and available answer token counts. A failed check or setup error produces a nonzero exit code. Keep the local result out of commits. See the [expected outcomes, measured run and manual rubric](docs/evaluation.md).

## Checks

Run frontend checks from the repository root:

```powershell
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build
```

Run backend checks from `backend/`:

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pyright
uv run --locked python -m pytest
uv run --locked python -m pytest tests/test_windows_postgres.py
uv lock --check
$env:MIGRATION_DATABASE_URL = "postgresql+psycopg://ci:ci@localhost:5432/careerlens"
uv run --locked alembic upgrade head --sql
Remove-Item Env:MIGRATION_DATABASE_URL
```

The full pytest suite includes a temporary SQLite Alembic upgrade/check, and `test_windows_postgres.py` checks SQLite migration behavior plus PostgreSQL SQL generation without connecting to PostgreSQL. The `upgrade head --sql` command above also renders SQL only. These checks do not substitute for live PostgreSQL verification. Set `CAREERLENS_RUN_POSTGRES_CONCURRENCY=1` in the backend test environment to run the opt-in row-lock regression tests against the configured PostgreSQL runtime role. Use the provider check and authenticated browser workflow for live integration evidence.
