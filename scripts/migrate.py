"""Apply migrations/*.sql in order, once each, recorded in schema_migrations.
Usage: python scripts/migrate.py            (DATABASE_URL)
       python scripts/migrate.py --test     (TEST_DATABASE_URL)"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.db import ROOT, connect  # noqa: E402


def migrate(url: str | None = None) -> list[str]:
    applied_now = []
    with connect(url) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
        for path in sorted((ROOT / "migrations").glob("*.sql")):
            if path.name in done:
                continue
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            applied_now.append(path.name)
    return applied_now


if __name__ == "__main__":
    url = None
    if "--test" in sys.argv:
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            sys.exit("TEST_DATABASE_URL is not set")
    names = migrate(url)
    print("applied:", ", ".join(names) if names else "nothing new")
