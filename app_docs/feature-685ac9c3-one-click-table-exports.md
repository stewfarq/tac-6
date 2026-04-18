# One-Click Table Exports

**ADW ID:** 685ac9c3
**Date:** 2026-04-18
**Specification:** specs/issue-1-adw-685ac9c3-sdlc_planner-one-click-table-exports.md

## Overview

Adds one-click CSV export for both stored tables and query results. A download button (⬇) appears to the left of the `×` button on each table in the "Available Tables" panel and to the left of the "Hide" button in the "Query Results" panel. Clicking either button streams a CSV file to the browser for immediate download via two new FastAPI endpoints.

## What Was Built

- `GET /api/table/{table_name}/export` — exports a full SQLite table as CSV
- `POST /api/query/export` — re-runs an NL query through the LLM pipeline and returns results as CSV
- Per-table download button (⬇) rendered inside each `table-item` header
- Per-results download button (⬇) rendered inside `.results-header`
- `triggerBlobDownload()` helper for programmatic browser file download
- `api.exportTable()` and `api.exportQueryResults()` API client methods
- Unit and security tests for both endpoints

## Technical Implementation

### Files Modified

- `app/server/server.py`: Added `_rows_to_csv()` helper, `GET /api/table/{table_name}/export` and `POST /api/query/export` endpoints with full error handling and logging
- `app/client/src/api/client.ts`: Added `exportTable(tableName)` and `exportQueryResults(request)` methods returning `Blob`
- `app/client/src/main.ts`: Added `triggerBlobDownload()`, `exportTable()`, `exportQueryResults()`, `initializeResultsExportButton()`; updated `displayTables()` to render per-table export buttons; tracks `lastQueryRequest` module-scoped variable
- `app/client/index.html`: Added `#export-results-button` to `.results-header` before `#toggle-results`
- `app/client/src/style.css`: Added `.export-button` and `.table-actions` styles
- `app/server/tests/core/test_export.py`: New test file covering success, 404, 400 (invalid identifier), LLM error, and dangerous SQL blocked paths
- `app/server/tests/test_sql_injection.py`: Extended with injection attempts against the new export endpoint

### Key Changes

- Both endpoints reuse `validate_identifier()`, `check_table_exists()`, and `execute_query_safely()` from `core/sql_security.py` — no new SQL injection surface introduced
- `_rows_to_csv()` uses `pandas.DataFrame.to_csv(index=False)` — no new dependencies (pandas is already a server dependency)
- Table export returns `Content-Disposition: attachment; filename="<table_name>.csv"`; query export uses a timestamped filename `query_results_YYYYMMDD_HHMMSS.csv`
- `lastQueryRequest` is stored at module scope in `main.ts` so the results export button always re-sends the most recent query payload
- Download buttons are wrapped in a `.table-actions` flex container alongside the existing `×` remove button

## How to Use

1. Upload a CSV/JSON/JSONL file to create a table — a ⬇ button appears immediately to the left of the `×` button in the "Available Tables" panel.
2. Click ⬇ on any table to download its full contents as `<table_name>.csv`.
3. Run a natural language query — a ⬇ button appears immediately to the left of the "Hide" button in the "Query Results" panel.
4. Click ⬇ in the results panel to download the query results as `query_results_YYYYMMDD_HHMMSS.csv`.

## Configuration

No additional configuration required. Both endpoints reuse existing `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` environment variables for the query-export LLM pipeline.

## Testing

```bash
# All server tests (includes new test_export.py)
cd app/server && uv run pytest

# Export-specific tests with verbose output
cd app/server && uv run pytest tests/core/test_export.py -v

# SQL injection regression check for new endpoints
cd app/server && uv run pytest tests/test_sql_injection.py -v

# TypeScript type check
cd app/client && bun tsc --noEmit

# Frontend production build
cd app/client && bun run build
```

## Notes

- **`Response` vs `StreamingResponse`**: Uses `Response` (full CSV in memory) — simpler to test and sufficient for SQLite-scale data. Swap to `StreamingResponse` if datasets grow large.
- **No new dependencies**: `pandas.DataFrame.to_csv()` is already available on the server.
- **Security posture**: Both endpoints route through the same `sql_security` helpers as `/api/query` and `DELETE /api/table/{name}`.
- **Future extension**: Format negotiation (CSV / JSON / XLSX) via `?format=` query param is a natural follow-up, out of scope for this issue.
