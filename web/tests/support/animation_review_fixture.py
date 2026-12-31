"""Create an animation review role in a fresh Playwright test database only."""

from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import sys


def main():
    runtime = Path(os.environ["MTG_E2E_RUNTIME_RESOLVED"]).resolve()
    root = Path(__file__).resolve().parents[3]
    db_path = runtime / "server.sqlite3"
    label, = sys.argv[1:]
    if (os.environ.get("MTG_E2E_ANIMATION_REVIEW") != "1"
            or runtime.parent != root / "local" or not re.fullmatch(r"playwright-animation-[0-9]+", runtime.name)
            or not re.fullmatch(r"Lab QA [0-9a-f]{12}", label) or db_path.resolve() != db_path
            or not db_path.is_file() or db_path.stat().st_nlink != 1):
        raise RuntimeError("Expected a disposable Playwright review directory and synthetic reviewer.")
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if (db.execute("SELECT count(*) FROM games").fetchone()[0]
                or db.execute("SELECT count(*) FROM access_grants").fetchone()[0]
                or db.execute("SELECT count(*) FROM guest_sessions WHERE is_system_account=0").fetchone()[0] != 1):
            raise RuntimeError("Use a new test directory with only the review fixture.")
        actor, = db.execute("""SELECT guest_id FROM guest_sessions
                            WHERE display_name=? AND revoked_at IS NULL AND is_system_account=0""", (label,))
        db.execute("""INSERT INTO access_roles VALUES
                   ('review-qa','Review QA','["admin.manage_roles","account.read","match.pause","match.resume"]')""")
        db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?, 'review-qa')", actor)


if __name__ == "__main__":
    main()
