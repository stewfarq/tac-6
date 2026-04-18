# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

tac-6 has two modules:

- **app/**: Natural Language SQL Interface web app — users upload CSV/JSON/JSONL, then query it in natural language; an LLM generates and executes the SQL
- **adws/**: AI Developer Workflow (ADW) — automation framework that integrates GitHub issues with Claude Code CLI to classify issues, plan, implement, test, review, document, and create PRs

## app/ Stack

- **Backend**: FastAPI + SQLite, run via `uv`, entry point `app/server/server.py`
- **Frontend**: Vite + TypeScript (vanilla, no framework), uses **bun**, entry point `app/client/index.html`
- **AI**: OpenAI (`gpt-4.1-mini`) or Anthropic (`claude-haiku-4-5`) — OpenAI takes unconditional priority if `OPENAI_API_KEY` is set, regardless of `llm_provider` in the request

## Commands

### Setup

```bash
# Backend
cd app/server
uv sync --all-extras

# Frontend
cd app/client
bun install
```

### Run

```bash
./scripts/start.sh          # Starts backend (:8000) + frontend (:5173), Ctrl+C stops both
```

Or individually:

```bash
cd app/server && uv run python server.py   # Hot reload enabled
cd app/client && bun run dev
```

### Test

```bash
cd app/server
uv run pytest                                        # All tests
uv run pytest tests/test_sql_injection.py -v         # Security tests only
```

### Frontend Build

```bash
cd app/client
bun run build
bun run preview
```

## Configuration

Copy `app/server/.env.sample` to `.env` and add API keys:

```
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
```

## app/ Architecture

### Request Flow

1. **Upload** (`file_processor.py`): pandas parses CSV/JSON/JSONL → column names sanitized → written to `db/database.db` via `df.to_sql(if_exists='replace')`
2. **Query** (`llm_processor.py`): schema injected into prompt → LLM generates SQL at temperature=0.1 → markdown fences stripped
3. **Execute** (`sql_processor.py`): query passed through `sql_security.py` → results returned as list of dicts
4. **Insights** (`insights.py`): min/max/avg for numeric columns, unique counts and top-5 most common for all columns

### Key Design Decisions

- **LLM routing**: OpenAI takes priority over Anthropic unconditionally — see `llm_processor.py` lines ~275–282
- **SQL security**: `core/sql_security.py` provides identifier validation, parameterized queries, and SQLite square bracket escaping. All new SQL operations must use `execute_query_safely()` and `validate_identifier()` from this module — never concatenate user input into SQL
- **Database path**: Hardcoded relative path `db/database.db` — backend must be run from `app/server/`
- **Type contract**: TypeScript interfaces in `client/src/types.d.ts` must stay in sync with Pydantic models in `server/core/data_models.py`
- **Dev proxy**: Vite proxies `/api/*` → `http://localhost:8000` in dev mode (`vite.config.ts`)
- **CORS**: FastAPI allows `http://localhost:5173` only

### API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/upload` | Upload CSV/JSON/JSONL file |
| POST | `/api/query` | NL → SQL → execute → results |
| GET | `/api/schema` | All tables and column metadata |
| POST | `/api/insights` | Column statistics for a table |
| GET | `/api/generate-random-query` | Generate a random NL query from schema |
| DELETE | `/api/table/{name}` | Remove a table |
| GET | `/api/health` | Health check + DB status |

## ADW System

### Environment Variables

```bash
export GITHUB_REPO_URL="https://github.com/owner/repository"
export ANTHROPIC_API_KEY="sk-ant-..."
export CLAUDE_CODE_PATH="/path/to/claude"     # Optional, defaults to "claude"
export GITHUB_PAT="ghp_..."                   # Optional, only if different from 'gh auth login'
export GITHUB_WEBHOOK_SECRET="..."            # Required for webhook trigger only
export ADW_DEBUG=true                         # Optional verbose output
```

### Running ADW

```bash
cd adws/

# Individual phases
uv run adw_plan.py <issue-number>              # Plan only
uv run adw_build.py <issue-number> <adw-id>   # Build only
uv run adw_test.py <issue-number> <adw-id>    # Test only (--skip-e2e flag available)
uv run adw_review.py <issue-number> <adw-id>  # Review only (--skip-resolution flag available)
uv run adw_document.py <issue-number> <adw-id>

# Orchestrators (most common)
uv run adw_plan_build.py <issue-number>
uv run adw_plan_build_test.py <issue-number>
uv run adw_plan_build_test_review.py <issue-number>
uv run adw_sdlc.py <issue-number>             # Full pipeline: plan+build+test+review+document

# Automation triggers
uv run adw_triggers/trigger_cron.py           # Poll GitHub every 20s
uv run adw_triggers/trigger_webhook.py        # Webhook server on port 8001
```

### ADW Architecture

- **State**: Each run gets a unique 8-char ADW ID. State is persisted in `agents/{adw_id}/adw_state.json` and piped between scripts as JSON via stdout/stdin, enabling composition: `uv run adw_plan.py 123 | uv run adw_build.py`
- **Agents**: `adw_modules/agent.py` wraps Claude Code CLI subprocess calls. Default model is `sonnet`; change at line 129 for `opus`
- **Branch naming**: `{type}-{issue_number}-{adw_id}-{slug}` (e.g., `feat-456-e5f6g7h8-add-user-auth`)
- **Workspace**: Each run creates `agents/{adw_id}/` with per-phase subdirectories and `raw_output.jsonl` logs
- **Issue triggers**: `trigger_cron.py` fires on new issues with no comments, or any issue where the latest comment is exactly `"adw"`

### ADW Core Modules

| File | Purpose |
|------|---------|
| `adw_modules/agent.py` | Claude Code CLI integration (model config here) |
| `adw_modules/state.py` | `ADWState` class for JSON piping between phases |
| `adw_modules/workflow_ops.py` | Core planning and building logic |
| `adw_modules/git_ops.py` | Branching, commits, PRs |
| `adw_modules/github.py` | GitHub API operations |
| `adw_modules/data_types.py` | Pydantic models |
