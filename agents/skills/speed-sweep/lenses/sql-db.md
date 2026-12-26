# Lens: SQL & Databases (PostgreSQL, MySQL, SQLite)

Load when auditing or optimizing SQL queries, ORMs, migrations, or database access layers.

## Hard safety rule: measurement target & DML guard

- **Confirmed local or disposable database ONLY** (effective host is loopback, Unix socket, or disposable container — check variable name, never print secrets). Never run `EXPLAIN ANALYZE`, seed scripts, or migrations against a shared, staging, or production database without explicit user confirmation via `ask_user`. Record the exact DB target in the Run Card.
- **Always guard `EXPLAIN ANALYZE`!** Even a `SELECT` can mutate state (volatile functions, `nextval()`, data-modifying CTEs). Wrap **every** `EXPLAIN (ANALYZE, BUFFERS)` inside `BEGIN; EXPLAIN (ANALYZE, BUFFERS) ...; ROLLBACK;` on a confirmed local/disposable DB — or use plain `EXPLAIN` (no `ANALYZE`) for DML when rollback safety is uncertain.
- **Shared-resource lane rule:** migrations and local DB schema changes are **single-owner**; isolate DB-touching parallel test runs with per-lane DB names or serialize them (`LOOP.md`).

## Deterministic counts & plan capture

Capture counts before timing, and always record **table row counts** beside every plan (a 200-row dev table picks `Seq Scan` regardless of indexes — run `ANALYZE` after seeding/indexing, and label unseeded local audits `"static, unverified at scale"`):

- **Queries per request / job:** capture via test-harness query counters (e.g., Django `CaptureQueriesContext`, SQLAlchemy `before_cursor_execute`, Prisma/pg query logger) committed into the frozen harness before Phase 2 so the count stays behind as a regression test.
- **Hotspot ranking source:** prefer `pg_stat_statements` (read-only) or slow-query logs when available rather than guessing frequency.
- **Engine-specific plan counters:**
  - **PostgreSQL (`EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)`):** total `shared hit + read` (stable across cache state; the hit/read *split* varies with cache), `temp read/written` (disk spills), `Heap Fetches` (on `Index Only Scan` — high count means un-vacuumed visibility map!), `Planning Time`, `Rows Removed by Filter`, actual vs. estimated rows, `Seq Scan` / large `Nested Loop` / external `Sort`.
  - **MySQL:** tabular `EXPLAIN` (`type=ALL`/`index`, `Using filesort`, `Using temporary`, key chosen) + `EXPLAIN ANALYZE` (actual time, rows, loops).
  - **SQLite (`EXPLAIN QUERY PLAN` + `ANALYZE`):** `SCAN` vs `SEARCH ... USING INDEX` / `USING COVERING INDEX`, `USE TEMP B-TREE FOR ORDER BY`.
- **Payload & locks:** rows/bytes returned per call, commit frequency in batch jobs, lock modes held across external I/O.

## High-ROI architectural & structural levers (slowest first)

1. **Eliminate round-trips & N+1s (Network + Latency — 10–100×):**
   - Replace per-row lazy loads or loop queries with a single `JOIN`, `WHERE id = ANY($1)` / `IN (...)`, CTE, or batch loader.
   - Batch writes via multi-row `INSERT`, `unnest($1::..., $2::...)`, `COPY`, or `ON CONFLICT` upserts in bounded chunks — stay safely under engine bind-parameter ceilings (**PostgreSQL & MySQL: 65,535 params**; **SQLite: `SQLITE_MAX_VARIABLE_NUMBER`, default 32,766** → size chunks ≤ `floor(limit / num_cols)`). Note when chunked commits change all-or-nothing atomicity.
   - Push filtering, aggregation, and pagination into SQL rather than materializing large sets in app memory.
2. **Fix access paths & scans (Disk/Buffers — 5–100×):**
   - **Sargable predicates:** replace `lower(email) = $1`, `date_trunc('day', ts) = $1`, or `col + 1 > $1` with range predicates (`ts >= $1 AND ts < $2`) or expression indexes; watch **implicit type casts and collation mismatches** (`varchar` vs `text`, int vs bigint) that silently disable indexes.
   - **Composite, covering (`INCLUDE`), partial (`WHERE active`), and FK indexes:** equality columns first, range/sort column last matching `ORDER BY`; index foreign keys used in joins or parent `DELETE` cascades. Note: Postgres **generic prepared plans** may skip partial indexes unless the predicate matches statically.
   - **Keyset (seek) pagination** (`WHERE (created_at, id) < ($1, $2) ORDER BY created_at DESC, id DESC LIMIT $3`) over deep `OFFSET`. Drop `SELECT *` on wide/TOASTed tables.
3. **Shrink work, sorts, and lock contention:**
   - Replace correlated subqueries with joins/window functions; use `EXISTS` over `COUNT(*)` when checking presence.
   - Never hold an open DB transaction across external HTTP/RPC calls or slow I/O.
   - Reuse prepared statements & connection pools; set explicit statement and lock timeouts.

## Safety floor & traps (must pass review)

- **Never add a blind `LIMIT` that silently truncates results!** Every bound must preserve contract: paginate to completion, or fetch `LIMIT max + 1` and reject loudly if exceeded.
- **Migration lock safety:** every new index adds write-amplification and can break Postgres HOT updates on frequently updated columns. On live Postgres tables, `CREATE INDEX CONCURRENTLY` **cannot run inside a transaction** (Django `atomic = False`, Alembic `autocommit_block`), and a failed concurrent build leaves an `INVALID` index that must be dropped.
- **Semantic equivalence traps:**
  - `N+1 → JOIN` can **double-count aggregates** (`SUM`/`COUNT`) on one-to-many joins.
  - `WHERE id = ANY($1)` returns rows **unordered** and omits missing IDs (preserve caller ordering and missing-ID handling).
  - ORM bulk methods (`bulk_create`, `update_many`) **skip model validations, signals/callbacks, and `updated_at` hooks**.
  - Check `NULL` semantics (`NOT IN` vs `NOT EXISTS`, `LEFT JOIN` predicate in `ON` vs `WHERE`), keyset tie-breakers, timezone boundaries, and isolation levels.

## Local knowledge pointers (when configured in `AGENTS.md`)

- `libsearch search "<topic>" --book postgresql-14-internals`
- `libsearch search "<topic>" --book designing-data-intensive-applications`
- `libsearch search "<topic>" --book database-architecture-paper`
