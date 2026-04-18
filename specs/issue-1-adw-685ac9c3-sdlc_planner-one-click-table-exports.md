# Feature: One Click Table Exports

## Metadata
issue_number: `1`
adw_id: `685ac9c3`
issue_json: `{"number":1,"title":"One Click Table Exports","body":"Using adw_plan_build_review add one click result export feature to get results as csv files.\n\nCreate two new endpoints to support these features.  One exporting tables, one for exporting query results.\n\nPlace a download button directly to the left of the 'x' icon for available tables.\nPlease a download button to the left of the 'hide' button for query results.\n\nUse the appropriate download button"}`

## Feature Description
Add one-click CSV export for both stored tables and query results. A small download (⬇) button appears directly to the left of the `×` button on each table in the "Available Tables" panel and directly to the left of the "Hide" button in the "Query Results" panel. Clicking either button streams a CSV file of the relevant rows to the user's browser for immediate download. The feature is backed by two new FastAPI endpoints that reuse the existing `sql_security.py` validation patterns so no new SQL injection surface is introduced.

## User Story
As a user of the Natural Language SQL Interface
I want to export tables and query results as CSV files with a single click
So that I can analyze, share, or archive my data outside the application without re-running queries or copying rows by hand.

## Problem Statement
Once a user uploads data and runs queries, the rows are trapped inside the SQLite database. The only action for a stored table is "delete", and the only action for query results is "hide" — there is no path to get the data out. Users are forced to manually copy rows from the HTML table or re-run the work in a different tool. This blocks downstream workflows (spreadsheet analysis, sharing with non-users, pipeline hand-off) and meaningfully reduces the app's value as a data tool.

## Solution Statement
Add two new backend endpoints that return CSV responses:

1. `GET /api/table/{table_name}/export` — exports a full table as CSV using validated identifiers and the existing `sql_security.py` safe-execution helpers.
2. `POST /api/query/export` — accepts the same `QueryRequest` payload as `/api/query`, generates SQL via the LLM pipeline, executes it through the same safety funnel, and returns the results as CSV.

Both endpoints return `text/csv` with a `Content-Disposition: attachment; filename="..."` header, letting browsers save the file directly without additional client parsing.

On the frontend, add two new download buttons:
- A per-table download button (⬇) rendered to the left of the existing `×` remove button inside every `table-item` header.
- A results download button (⬇) rendered to the left of the existing `Hide` toggle button inside `.results-header`.

Each click issues the corresponding API request, receives a `Blob`, and triggers a programmatic download via a temporary `<a>` element — no navigation, no page reload.

## Relevant Files
Use these files to implement the feature:

### Backend
- `app/server/server.py` — Add the two new endpoints. Use the existing `DELETE /api/table/{table_name}` handler (lines 270–305) and `POST /api/query` handler (lines 111–148) as templates for validation, error-handling, and logging patterns.
- `app/server/core/sql_security.py` — Reuse `validate_identifier()`, `check_table_exists()`, `execute_query_safely()`, and `validate_sql_query()`. Do not introduce any raw-string SQL concatenation.
- `app/server/core/sql_processor.py` — Reuse `execute_sql_safely()` for the query-export endpoint so the export path goes through the same safety funnel as `/api/query`.
- `app/server/core/llm_processor.py` — Reuse `generate_sql()` for the query-export endpoint so exports honor the same LLM routing as `/api/query`.
- `app/server/core/data_models.py` — Reuse `QueryRequest`; do not introduce a new request model (the request shape is identical to `/api/query`).
- `app/server/tests/` — Follow the existing pytest + sqlite/mock pattern used by `test_sql_injection.py` and `tests/core/test_llm_processor.py`.

### Frontend
- `app/client/index.html` — Add a new `#export-results-button` inside `.results-header` (lines 32–36), positioned immediately before `#toggle-results`.
- `app/client/src/main.ts` — Update `displayTables()` (lines 254–323) to render the per-table download button inside each `table-item` header, to the left of the remove button. Wire both buttons to new handlers `exportTable(tableName)` and `exportQueryResults()`. Store the most recent `QueryRequest` in a module-scoped variable so the results export button knows what to re-send.
- `app/client/src/api/client.ts` — Add `api.exportTable(tableName)` and `api.exportQueryResults(request)` methods that return `Blob` (not JSON).
- `app/client/src/types.d.ts` — Only touch if a new request/response model is added (none planned).
- `app/client/src/style.css` — Add styling for a new `.export-button` class that visually harmonizes with `.remove-table-button` inside `.table-header` and with `.toggle-button` inside `.results-header`.

### E2E Testing
- `.claude/commands/test_e2e.md` — Read this before creating the new E2E test file to understand the E2E harness conventions.
- `.claude/commands/e2e/test_basic_query.md` — Read this as a reference template for the new E2E test's structure, step style, and screenshot conventions.

### Documentation (conditional)
- `README.md` — Update the "API Endpoints" list and the "Usage" section to mention the two new download buttons, per `.claude/commands/conditional_docs.md` (task touches `app/server` and `app/client`).
- `app/client/src/style.css` — Per `conditional_docs.md`, read before adjusting client styles.

### New Files
- `specs/issue-1-adw-685ac9c3-sdlc_planner-one-click-table-exports.md` — This plan.
- `.claude/commands/e2e/test_table_exports.md` — New E2E test that validates both download flows (table export and query-results export) end-to-end, including visual verification screenshots.
- `app/server/tests/core/test_export.py` — New unit/integration test file covering both export endpoints: success and failure paths, identifier validation, missing-table handling, and CSV content correctness.

## Implementation Plan

### Phase 1: Foundation
1. Decide on the CSV generation approach: use `pandas.DataFrame.to_csv(index=False)`. Pandas is already a server dependency — no new package required.
2. Decide on response type: use FastAPI's `Response(content=csv_str, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="..."'})`. A simple `Response` keeps the endpoint synchronous and makes it trivial to assert exact body content in tests. `StreamingResponse` is not needed at SQLite scale.
3. Establish a shared helper `_rows_to_csv(columns: list[str], rows: list[dict]) -> str` as a private top-level function in `server.py` next to the new endpoints. This avoids a speculative new module while keeping both endpoints DRY.

### Phase 2: Core Implementation
1. **Backend — `GET /api/table/{table_name}/export`**
   - Validate `table_name` with `validate_identifier(table_name, "table")`; on `SQLSecurityError`, raise `HTTPException(400)`.
   - Open a SQLite connection; call `check_table_exists(conn, table_name)` → `HTTPException(404)` if missing.
   - Execute `SELECT * FROM {table}` via `execute_query_safely()` with an identifier parameter.
   - Convert rows to CSV via the shared `_rows_to_csv()` helper.
   - Return `Response(content=csv, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{table_name}.csv"'})`.
   - Log request, row count, and any errors, matching the style used by the delete endpoint.

2. **Backend — `POST /api/query/export`**
   - Accept the existing `QueryRequest` model.
   - Run the same pipeline as `/api/query`: load schema via `get_database_schema()`, call `llm_processor.generate_sql()`, call `execute_sql_safely()`.
   - On success, convert rows to CSV via the shared helper.
   - Build a download filename: `query_results_{YYYYMMDD_HHMMSS}.csv`.
   - Return as `Response(..., media_type="text/csv", headers={...})`.
   - On LLM or SQL error, raise `HTTPException(400)` with the error message — matches the existing failure path.

3. **Frontend — API client (`src/api/client.ts`)**
   - Add `async exportTable(tableName: string): Promise<Blob>` that fetches `${API_BASE_URL}/table/${encodeURIComponent(tableName)}/export` and returns `response.blob()` on 2xx, throws otherwise.
   - Add `async exportQueryResults(request: QueryRequest): Promise<Blob>` that POSTs to `${API_BASE_URL}/query/export` with JSON headers and returns `response.blob()`.

4. **Frontend — Buttons and handlers (`src/main.ts`, `index.html`, `style.css`)**
   - In `index.html`, add `<button id="export-results-button" class="export-button" title="Download CSV">⬇</button>` to `.results-header` immediately before `#toggle-results`.
   - In `displayTables()`, inside each `table-item` header, wrap a new export button (⬇) and the existing remove button in a small flex container, with the export button rendered first (visually to the left of `×`).
   - In `displayResults()`, store the last-submitted `QueryRequest` in a module-scoped variable (e.g. `lastQueryRequest`). Wire `#export-results-button` to call `api.exportQueryResults(lastQueryRequest)` and trigger a download.
   - Implement a small helper `triggerBlobDownload(blob: Blob, filename: string)` co-located in `main.ts` that creates an object URL, attaches a hidden `<a download>`, clicks it, and revokes the URL.
   - In `style.css`, add a `.export-button` class matching the hover/sizing conventions of `.remove-table-button` and `.toggle-button` so both contexts look native.

5. **Error handling**
   - On non-2xx responses, show a friendly error via the existing `displayError()`, mirroring how `removeTable()` surfaces errors.
   - If the user clicks the results export button before running any query, no-op cleanly (the button is hidden in that state anyway since `results-section` is `display: none` until results exist).

### Phase 3: Integration
1. Ensure the download buttons are refreshed whenever `displayTables()` or `displayResults()` re-renders (after upload, delete, or new query).
2. Keep TypeScript types unchanged — no new request/response models are introduced.
3. Confirm CORS continues to work — `Content-Disposition` is a simple response header and needs no preflight change.
4. Update `README.md` with the two new endpoints and the new UI affordances.
5. Run the full validation command suite to confirm zero regressions.

## Step by Step Tasks
IMPORTANT: Execute every step in order, top to bottom.

### 1. Read supporting docs
- Read `README.md` fully.
- Read `.claude/commands/conditional_docs.md` and confirm the matched conditions (client, server, style).
- Read `.claude/commands/test_e2e.md` and `.claude/commands/e2e/test_basic_query.md` to internalize the E2E test format before writing the new E2E test.
- Read `app/client/src/style.css` before making style changes.

### 2. Create the E2E test file (UI feature — do this early so it guides implementation)
- Create `.claude/commands/e2e/test_table_exports.md` based on the structure of `test_basic_query.md`.
- The test should:
  1. Navigate to the app.
  2. Upload the users sample dataset.
  3. **Verify** each `table-item` header contains a download button immediately to the left of the `×` button.
  4. Click the download button for the `users` table; **verify** via `mcp__playwright__browser_network_requests` that a `text/csv` response was received from `/api/table/users/export`.
  5. Run a query (e.g. "Show all users").
  6. **Verify** `.results-header` contains a download button immediately to the left of the `Hide` button.
  7. Click the results download button; **verify** a `text/csv` response is received from `/api/query/export`.
  8. Take 2 screenshots (tables panel with new button, results panel with new button).

### 3. Backend — add CSV helper and export endpoints
- In `app/server/server.py`:
  - Import `Response` from `fastapi.responses` (if not already imported).
  - Add a private helper `_rows_to_csv(columns, rows) -> str` using `pandas.DataFrame(rows, columns=columns).to_csv(index=False)`.
  - Add `GET /api/table/{table_name}/export` implementing the logic from Phase 2 step 1.
  - Add `POST /api/query/export` implementing the logic from Phase 2 step 2.
  - Add structured logging for both endpoints (request arrival, row count, errors) consistent with existing handlers.

### 4. Backend — tests
- Create `app/server/tests/core/test_export.py` with cases:
  - `test_export_table_success` — seeds a small table, calls `/api/table/{name}/export`, asserts status 200, `Content-Type` starts with `text/csv`, `Content-Disposition` contains the table name, and the CSV body round-trips through `pandas.read_csv` back to the original rows.
  - `test_export_table_missing` — calls the endpoint against a non-existent table, asserts 404.
  - `test_export_table_invalid_identifier` — calls with a name containing a space or SQL keyword, asserts 400.
  - `test_export_query_success` — monkey-patches `generate_sql` to return a fixed safe SQL string, POSTs to `/api/query/export`, asserts CSV body matches and filename matches `query_results_\d{8}_\d{6}\.csv`.
  - `test_export_query_llm_error` — monkey-patches `generate_sql` to raise, asserts 400 with the error surfaced in the body.
  - `test_export_query_dangerous_sql_blocked` — `generate_sql` returns `DROP TABLE users`; assert the same block the existing `/api/query` path produces, with 400 status.
- Extend `app/server/tests/test_sql_injection.py` with an injection attempt against `/api/table/{name}/export` using a crafted `{name}` and confirm it returns 400 and does not alter the database.

### 5. Frontend — API client
- In `app/client/src/api/client.ts`, add `exportTable(tableName)` and `exportQueryResults(request)` methods returning `Blob`. Use the existing fetch error-handling pattern but return `response.blob()` on success.

### 6. Frontend — HTML scaffolding
- In `app/client/index.html`, add `<button id="export-results-button" class="export-button" title="Download CSV">⬇</button>` to `.results-header`, positioned immediately before `#toggle-results`.

### 7. Frontend — main.ts wiring
- Add a module-scoped `lastQueryRequest: QueryRequest | null = null`; populate it inside the query-submit handler before calling `api.processQuery`.
- In `displayTables()`, wrap the remove button and a new export button in a flex container inside `table-header`. Bind the export button's `onclick` to a new `exportTable(tableName)` function that calls the API client, then invokes `triggerBlobDownload(blob, \`${tableName}.csv\`)`.
- Wire `#export-results-button` to a new `exportQueryResults()` function that uses `lastQueryRequest` and invokes `triggerBlobDownload(blob, \`query_results_${timestamp}.csv\`)`.
- Implement `triggerBlobDownload(blob, filename)` co-located in `main.ts`.
- Use `displayError()` to surface any API failures.

### 8. Frontend — styling
- In `app/client/src/style.css`, add a `.export-button` class that matches the sizing, colors, and hover behavior of `.remove-table-button` inside `.table-header` and harmonizes with `.toggle-button` inside `.results-header`. Prefer a single context-agnostic class over two variants.

### 9. README updates
- In `README.md`, add `/api/table/{name}/export` and `/api/query/export` rows to the API Endpoints list and mention the download buttons in the Usage section.

### 10. Manual smoke test
- Run `./scripts/start.sh`, upload the sample users dataset, click the per-table download button, verify a `users.csv` file downloads with correct contents. Run a query, click the results export button, verify the downloaded CSV contains the query's rows.

### 11. Run validation commands
- Execute every command listed in the `Validation Commands` section. All commands must exit zero. Then run the new E2E test per `.claude/commands/test_e2e.md` and confirm it passes.

## Testing Strategy

### Unit Tests
- **`test_export.py`** (backend, pytest):
  - CSV correctness — round-trip rows through `pandas.read_csv` and compare to expected.
  - Headers — `Content-Type` starts with `text/csv` and `Content-Disposition` contains a quoted filename matching the table name (table export) or the timestamp pattern (query export).
  - Status codes — 200 success, 400 for invalid identifier / dangerous SQL, 404 for missing table.
  - LLM routing — both OpenAI and Anthropic branches exercised via mocked clients (mirror the existing pattern in `tests/core/test_llm_processor.py`).
  - Empty result set — endpoint returns a CSV containing only the header row.
- **`test_sql_injection.py`** extension — a crafted `{table_name}` with injection attempts returns 400 (not 500) and does not alter the database.

### Edge Cases
- Table name containing spaces or SQL keywords — rejected by `validate_identifier` → 400.
- Very large tables (1k+ rows) — CSV returned without truncation; assert row count.
- Empty table — CSV has headers only.
- Query whose generated SQL returns zero rows — endpoint still returns 200 with a header-only CSV.
- Query whose generated SQL is blocked by `validate_sql_query` — endpoint returns 400 with a clear error message (not a malformed CSV).
- Frontend: user clicks the results-export button before any query has run — button is hidden, but if somehow triggered, the handler no-ops cleanly.
- Frontend: user clicks the export button repeatedly in quick succession — each click issues its own request; no shared state corruption.

## Acceptance Criteria
- `GET /api/table/{table_name}/export` returns a `text/csv` response with a `Content-Disposition: attachment; filename="<name>.csv"` header containing the full contents of the named table.
- `POST /api/query/export` returns a `text/csv` response whose body matches the rows that `/api/query` would return for the same request, with a timestamped filename.
- Both endpoints reject invalid identifiers and dangerous SQL with 400-level status codes and never expose raw SQL errors.
- The "Available Tables" panel shows a download button immediately to the left of the `×` button on every `table-item`.
- The "Query Results" panel shows a download button immediately to the left of the "Hide" button.
- Clicking either button triggers a browser-native file download with the correct filename and contents.
- All existing tests continue to pass; new tests in `test_export.py` pass.
- The new E2E test `.claude/commands/e2e/test_table_exports.md` passes.
- `bun tsc --noEmit` and `bun run build` exit zero.
- No new lint or type errors are introduced.

## Validation Commands
Execute every command to validate the feature works correctly with zero regressions.

- `cd app/server && uv run pytest` — Run all server tests (including the new `test_export.py`) to validate zero regressions.
- `cd app/server && uv run pytest tests/core/test_export.py -v` — Run the new export-specific tests with verbose output.
- `cd app/server && uv run pytest tests/test_sql_injection.py -v` — Confirm the new endpoints do not introduce injection regressions.
- `cd app/client && bun tsc --noEmit` — Validate TypeScript types across frontend changes.
- `cd app/client && bun run build` — Validate the frontend production build succeeds.
- Read `.claude/commands/test_e2e.md`, then read and execute the new E2E test file `.claude/commands/e2e/test_table_exports.md` to validate the full click-to-download flow works.

## Notes
- **No new dependencies.** `pandas` is already a server dependency; its `DataFrame.to_csv()` is sufficient for CSV generation. No `uv add` call is required.
- **Why `Response` instead of `StreamingResponse`.** SQLite queries in this app are in-memory-sized; building the full CSV string is simpler and makes testing trivial. If future datasets grow, swap to `StreamingResponse` without changing the HTTP contract.
- **Why reuse `QueryRequest`.** The export-query endpoint is semantically identical to `/api/query` apart from its response format — a new request model would be pure duplication.
- **Icon choice.** A single ⬇ Unicode character avoids bundling an icon library and matches the minimalist aesthetic of the existing `×` button.
- **Future extension.** A natural follow-up is format negotiation (CSV / JSON / XLSX) via an `?format=` query param or `Accept` header; out of scope for this issue.
- **Security posture.** Both endpoints route through the same `sql_security` helpers used by `/api/query` and `DELETE /api/table/{name}`, so the new endpoints inherit identical protections. Any future hardening of those shared helpers automatically applies to export.
