"""
Tests for the CSV export endpoints: /api/table/{name}/export and /api/query/export
"""

import io
import os
import re
import sqlite3
import tempfile
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import server
from server import app


_real_sqlite_connect = sqlite3.connect


@pytest.fixture
def test_db():
    """Create a temporary on-disk SQLite database with seed data and wire the
    server + sql_processor to use it."""
    db_file = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    db_file.close()

    conn = _real_sqlite_connect(db_file.name)
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT,
            age INTEGER
        )
        """
    )
    cursor.execute(
        "INSERT INTO users (name, email, age) VALUES (?, ?, ?)",
        ("Alice", "alice@example.com", 30),
    )
    cursor.execute(
        "INSERT INTO users (name, email, age) VALUES (?, ?, ?)",
        ("Bob", "bob@example.com", 25),
    )
    conn.commit()
    conn.close()

    def fake_connect(_path, *args, **kwargs):
        return _real_sqlite_connect(db_file.name, *args, **kwargs)

    with patch("server.sqlite3.connect", side_effect=fake_connect), patch(
        "core.sql_processor.sqlite3.connect", side_effect=fake_connect
    ):
        yield db_file.name

    os.unlink(db_file.name)


@pytest.fixture
def client():
    return TestClient(app)


class TestExportTable:
    def test_export_table_success(self, test_db, client):
        response = client.get("/api/table/users/export")

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        assert 'filename="users.csv"' in response.headers["content-disposition"]

        df = pd.read_csv(io.StringIO(response.text))
        assert list(df.columns) == ["id", "name", "email", "age"]
        assert len(df) == 2
        assert set(df["name"]) == {"Alice", "Bob"}

    def test_export_table_missing(self, test_db, client):
        response = client.get("/api/table/nonexistent/export")
        assert response.status_code == 404

    def test_export_table_invalid_identifier(self, test_db, client):
        # SQL keyword as identifier is rejected by validate_identifier
        response = client.get("/api/table/SELECT/export")
        assert response.status_code == 400

    def test_export_table_injection_attempt(self, test_db, client):
        # Injection attempt in table name should be rejected with 400
        # The path segment is URL-encoded but will fail the identifier regex
        response = client.get("/api/table/users%20OR%201%3D1/export")
        assert response.status_code == 400

        # The users table should still exist with its original rows
        conn = _real_sqlite_connect(test_db)
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        conn.close()
        assert count == 2

    def test_export_table_empty(self, test_db, client):
        conn = _real_sqlite_connect(test_db)
        conn.execute("CREATE TABLE empty_table (id INTEGER, label TEXT)")
        conn.commit()
        conn.close()

        response = client.get("/api/table/empty_table/export")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        # Header-only CSV: first line is columns, nothing after
        lines = [ln for ln in response.text.splitlines() if ln.strip()]
        assert lines == ["id,label"]


class TestExportQuery:
    def test_export_query_success(self, test_db, client):
        with patch("server.generate_sql", return_value="SELECT * FROM users ORDER BY id"):
            response = client.post(
                "/api/query/export",
                json={"query": "show users", "llm_provider": "openai"},
            )

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        disposition = response.headers["content-disposition"]
        assert re.search(r'filename="query_results_\d{8}_\d{6}\.csv"', disposition)

        df = pd.read_csv(io.StringIO(response.text))
        assert list(df.columns) == ["id", "name", "email", "age"]
        assert len(df) == 2

    def test_export_query_llm_error(self, test_db, client):
        with patch("server.generate_sql", side_effect=Exception("LLM down")):
            response = client.post(
                "/api/query/export",
                json={"query": "show users", "llm_provider": "openai"},
            )

        assert response.status_code == 400
        assert "LLM down" in response.text

    def test_export_query_dangerous_sql_blocked(self, test_db, client):
        with patch("server.generate_sql", return_value="DROP TABLE users"):
            response = client.post(
                "/api/query/export",
                json={"query": "wipe users", "llm_provider": "openai"},
            )

        assert response.status_code == 400
        assert "Security error" in response.text or "dangerous" in response.text.lower()

        # Ensure the table still exists
        conn = _real_sqlite_connect(test_db)
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        conn.close()
        assert count == 2

    def test_export_query_empty_results(self, test_db, client):
        with patch(
            "server.generate_sql",
            return_value="SELECT * FROM users WHERE age > 1000",
        ):
            response = client.post(
                "/api/query/export",
                json={"query": "nobody", "llm_provider": "openai"},
            )

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        # Empty result set: zero columns, zero rows -> empty body
        assert response.text.strip() == ""


class TestRowsToCsvHelper:
    def test_rows_to_csv_basic(self):
        csv_str = server._rows_to_csv(
            ["id", "name"],
            [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}],
        )
        df = pd.read_csv(io.StringIO(csv_str))
        assert list(df.columns) == ["id", "name"]
        assert len(df) == 2

    def test_rows_to_csv_empty(self):
        csv_str = server._rows_to_csv(["id", "name"], [])
        lines = [ln for ln in csv_str.splitlines() if ln.strip()]
        assert lines == ["id,name"]
