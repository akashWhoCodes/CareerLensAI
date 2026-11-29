# Windows PostgreSQL Compatibility Plan

> **Execution:** Inline implementation in this session. Do not commit.

**Goal:** Make Alembic migrations synchronous while keeping the FastAPI SQLAlchemy runtime asynchronous and psycopg-compatible on Windows.

**Architecture:** Run Alembic with SQLAlchemy's synchronous engine and psycopg 3. Normalize only the SQLite `aiosqlite` URL used by migration checks. Keep the existing `uvicorn --reload` local command and verify its Windows SelectorEventLoop behavior.

**Constraints:** Keep migration/runtime credentials separate; retain Linux, Docker, and production behavior; preserve migration revisions and schema; add no driver or dependency; never print database URLs or credentials.

## Tasks

### 1. Migration and runtime regression coverage

- [x] Add a SQLite Alembic test proving migrations run without `asyncio.run()` and honor `MIGRATION_DATABASE_URL`.
- [x] Add a Windows-only check that the documented Uvicorn reload configuration creates `SelectorEventLoop` and keeps the runtime SQLAlchemy engine async with psycopg.

### 2. Synchronous Alembic execution

- [x] Replace the async migration engine and `asyncio.run()` with `create_engine()` and a synchronous connection.
- [x] Convert `sqlite+aiosqlite` migration URLs to the synchronous `sqlite` dialect while retaining all other URLs.
- [x] Preserve offline migration generation and runtime `AsyncEngine`/`AsyncSession`.

### 3. Documentation and verification

- [x] Document supported local startup and migration commands, including the Windows event-loop requirement.
- [x] Run Ruff, format check, Pyright, pytest, lock/dependency verification, SQLite migration consistency, offline PostgreSQL rendering, and `git diff --check`.
- [x] Record that live PostgreSQL was not tested; do not inspect or log `.env` credentials.
