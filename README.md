# CareerLensAI

CareerLensAI is a private, document-grounded career intelligence workspace. The default frontend is an interactive mock using synthetic documents and answers. An opt-in live mode connects Supabase Auth, the FastAPI backend, private S3-compatible storage, PostgreSQL and OpenAI.

The frontend links to this repository's source code and identifies its AGPL-3.0 license. A production deployment must link to the exact corresponding source version using a release tag or commit permalink, not a moving branch link.

## Run the mock frontend

Requirements: Node.js 20.9 or newer and Corepack (or pnpm 12 directly).

```powershell
corepack pnpm install
corepack pnpm dev
```

Open [http://localhost:3000](http://localhost:3000). Mock mode is the default and makes no backend, Supabase, storage or model calls. Uploaded PDFs stay in the current browser session; synthetic PDFs power sample answers and citations.

## Run the live backend locally

Requirements: Python 3.12, uv, a configured Supabase project with PostgreSQL and private S3-compatible Storage, and an OpenAI API key.

Configure `backend/.env` from `backend/.env.example`. Keep `DATABASE_URL` on a least-privilege runtime role and set `MIGRATION_DATABASE_URL` to the separate schema-owner role for Alembic. Configure the Auth issuer/JWKS URLs, private bucket and S3 endpoint, and the approved OpenAI model. Do not commit environment files or put credentials in command history.

Start FastAPI in a backend PowerShell terminal:

```powershell
cd backend
uv sync --locked
Copy-Item .env.example .env
# Add the configured values to .env locally.
uv run alembic upgrade head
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

The backend supports authenticated source upload, processing, listing, preview and deletion, plus persisted conversations and grounded turns. PDF uploads are bounded and privately stored; model output uses a validated structured response. Completed-turn responses include available model, token and provider-latency metadata for the authenticated owner. Provider failures and unsafe citations return stable errors without exposing raw provider messages or credentials.

## Verify providers and run the authenticated browser workflow

From `backend/`, run the optional live provider check after local configuration. It performs a PostgreSQL runtime-role write/read/rollback, a temporary private-storage put/get/presign/delete, and native processing of the checked-in synthetic resume. Its output contains status, model, latency and page count only.

```powershell
uv run python -m scripts.verify_live_providers
```

For the full browser workflow, keep FastAPI running and use a dedicated empty Supabase test account. From the repository root run:

```powershell
.\scripts\run-live-e2e.ps1
```

The script starts an isolated frontend on an available loopback port and verifies that an unauthenticated workspace request reaches FastAPI before testing sign-in. It reads optional `TU_USERNAME` and `TU_PASSWORD` values from the root `.env.local` for the Playwright runner; `TU_USERNAME` must be the email registered in the same Supabase project as the configured public URL and key. If either variable is missing, it prompts for the email and securely prompts for the password. These values are masked from the Next.js process and are not included in browser bundles or test output. The test signs in, uploads synthetic PDFs, checks structured answers and citations, changes selected sources, replaces the active resume, and removes created source objects. Its output reports per-turn model, provider and browser latency, and available token counts without printing document text or signed preview URLs. Sanitized proxy request/response diagnostics are saved to `test-results/live-proxy-diagnostics.log`. Use only an empty test workspace: existing sources cause the test to skip so it cannot alter existing documents. The test conversation remains in that test account's history.

Live tests disable Playwright traces, screenshots and video. Do not paste credentials into chat or commit local environment files.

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
uv lock --check
uv run ruff check app tests scripts
uv run ruff format --check app tests scripts
uv run pyright app
uv run python -m pytest
```

The automated backend API and migration tests use SQLite and fake external providers. PostgreSQL offline SQL rendering and a temporary SQLite upgrade/check verify migration portability; neither substitutes for live PostgreSQL verification. Use the provider check and authenticated browser workflow for live integration evidence.
