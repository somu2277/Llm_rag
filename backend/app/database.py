"""Local SQLite data model. This application uses one server/worker process."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3, os

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
 password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','employee')),
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS groups (
 name TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS account_groups (
 account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 group_name TEXT NOT NULL REFERENCES groups(name),
 PRIMARY KEY(account_id,group_name)
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 csrf TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_failures (
 username TEXT PRIMARY KEY COLLATE NOCASE, count INTEGER NOT NULL, first_attempt INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
 id INTEGER PRIMARY KEY, source_key TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
 department TEXT NOT NULL DEFAULT 'General', source_type TEXT NOT NULL DEFAULT 'upload',
 active_version_id INTEGER, revision INTEGER NOT NULL DEFAULT 0,
 state TEXT NOT NULL DEFAULT 'active' CHECK(state IN ('active','retired'))
);
CREATE TABLE IF NOT EXISTS versions (
 id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents(id),
 version_number INTEGER NOT NULL, sha256 TEXT NOT NULL, source_name TEXT NOT NULL,
 storage_name TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(document_id,version_number)
);
CREATE TABLE IF NOT EXISTS document_acl (
 document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 group_name TEXT NOT NULL REFERENCES groups(name),
 PRIMARY KEY(document_id,group_name)
);
CREATE TABLE IF NOT EXISTS chunks (
 id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES versions(id),
 ordinal INTEGER NOT NULL, locator TEXT NOT NULL, text TEXT NOT NULL,
 UNIQUE(version_id,ordinal)
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(title,text,tokenize='unicode61');
CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY, source_key TEXT NOT NULL, title TEXT NOT NULL,
 department TEXT NOT NULL, source_name TEXT NOT NULL, storage_name TEXT NOT NULL,
 source_type TEXT NOT NULL, groups_json TEXT NOT NULL, expected_revision INTEGER,
 actor_id INTEGER REFERENCES accounts(id),
 status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','complete','failed')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 result_json TEXT, error TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_jobs_active ON jobs(source_key) WHERE status IN ('queued','running');
CREATE TABLE IF NOT EXISTS audit_events (
 id INTEGER PRIMARY KEY, actor_id INTEGER REFERENCES accounts(id),
 event TEXT NOT NULL, target TEXT, outcome TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS feedback (
 id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL REFERENCES accounts(id),
 document_id INTEGER NOT NULL REFERENCES documents(id), useful INTEGER NOT NULL CHECK(useful IN (0,1)),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_chunks_version ON chunks(version_id);
CREATE INDEX IF NOT EXISTS ix_acl_group ON document_acl(group_name);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS ix_sessions_expiry ON sessions(expires);
INSERT OR IGNORE INTO groups(name) VALUES ('employee'),('finance'),('hr'),('it');
"""

def settings(root=None):
    root=Path(root or os.environ.get("VAULTSEARCH_DATA_DIR","data")).resolve()
    root.mkdir(parents=True,exist_ok=True)
    storage=root/"files"; storage.mkdir(exist_ok=True)
    return root/"vaultsearch.db",storage

@contextmanager
def connect(db_path):
    db=sqlite3.connect(db_path,timeout=15)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def init_db(db_path):
    Path(db_path).parent.mkdir(parents=True,exist_ok=True)
    with connect(db_path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)

def audit(db, actor, event, target=None, outcome="ok"):
    db.execute("INSERT INTO audit_events(actor_id,event,target,outcome) VALUES (?,?,?,?)",(actor,event,None if target is None else str(target),outcome))
