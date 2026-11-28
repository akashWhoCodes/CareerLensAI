# CareerLensAI

CareerLensAI is a document-grounded career intelligence workspace. The frontend remains an interactive mock with synthetic sample documents and answers; it makes no backend or live AI/storage calls. A separate v0.0.4 backend implementation is underway for authenticated PDF ingestion.

The application header links to this repository's source code, and Mock mode identifies its AGPL-3.0 license. A production deployment must link to the exact corresponding source version using its release tag or commit permalink; it must not point to a different deployed version through a moving branch link.

## Run the mock frontend

Requirements: Node.js 20.9 or newer and Corepack (or pnpm 12 directly).

```powershell
corepack pnpm install
corepack pnpm dev
```

Open [http://localhost:3000](http://localhost:3000).

To check the project:

```powershell
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build
```

The mock accepts PDF `File` objects in the current browser session. Their bytes stay local and are not parsed or sent anywhere. Synthetic PDFs power the sample fit, skill-gap, comparison and citation responses. The workspace labels simulated content; it is not evidence of real inference.

## Backend API (v0.0.4 in progress)

The private FastAPI API supports verified JWT authentication, owner-scoped source versions, bounded PDF upload, native PDF processing through the OpenAI Responses API, private S3-compatible storage through boto3, short-lived preview links and retryable deletion. Its persistence layer uses SQLAlchemy 2.0 `AsyncSession` with psycopg 3 and Alembic migrations. This API is not yet connected to the mock frontend; the Next.js proxy and live workspace adapter remain follow-up work.

Requirements: Python 3.12 and uv. Configure a PostgreSQL database, Supabase Auth issuer/JWKS, S3-compatible Storage credentials and endpoint, an OpenAI API key, and the approved model name before processing real PDFs. The runtime `DATABASE_URL` should use a least-privilege application role. `MIGRATION_DATABASE_URL` is used by Alembic and may use a separate schema-owner role.

Create the private bucket named by `S3_BUCKET` before uploading; the API does not create buckets or change their access policy.

```powershell
cd backend
uv sync
Copy-Item .env.example .env
# Edit .env with the configured service URLs, credentials and model.
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

The API listens on `http://localhost:8000`. Send a Supabase access token as a bearer token to `/api/v1/sources`. Upload a PDF with multipart fields `kind=resume|job_description` and `file`; confirm resume replacement with `replaceActiveResume=true`. Then call `/api/v1/sources/{version_id}/process` to extract and persist page-indexed evidence. Use `/preview` for a short-lived authorized URL. The source APIs also provide list, status, retry-upload, and delete operations.

Run the backend checks from `backend/`:

```powershell
uv run python -m pytest -q
uv run ruff check app tests migrations
```

The checked-in migration is provider-independent SQLAlchemy/Alembic schema code and can be used with PostgreSQL. The available automated integration tests use SQLite and fake Auth, Storage, and document processing. A live PostgreSQL/Supabase/OpenAI upload has not been verified; local Supabase/Compose setup and browser integration are still pending. Use only synthetic PDFs for testing.
