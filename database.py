"""SQLite connection and schema setup for the PEL project."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / 'storage' / 'pel.db'


@contextmanager
def connect(db_path=DEFAULT_DB, readonly=False):
    path = Path(db_path).resolve()
    if readonly:
        connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=30)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    connection.execute('PRAGMA busy_timeout=30000')
    try:
        yield connection
    finally:
        connection.close()


def init_database(db_path=DEFAULT_DB):
    with connect(db_path) as connection:
        connection.executescript((ROOT / 'schema.sql').read_text(encoding='utf-8'))
        connection.execute("INSERT OR IGNORE INTO schema_metadata VALUES('schema_version', '1')")
        connection.commit()
