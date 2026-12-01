"""Versioned SQLite tables owned exclusively by the runtime state store."""

import sqlite3

APPLICATION_ID = 0x50504145

MIGRATIONS = (
    (
        """CREATE TABLE workflows (
            id TEXT PRIMARY KEY, snapshot TEXT NOT NULL
        )""",
        """CREATE TABLE evidence (
            sequence INTEGER PRIMARY KEY, workflow_id TEXT NOT NULL REFERENCES workflows(id),
            evidence_id TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE (workflow_id, evidence_id)
        )""",
        """CREATE TABLE decisions (
            sequence INTEGER PRIMARY KEY, workflow_id TEXT NOT NULL REFERENCES workflows(id),
            recorded_at TEXT NOT NULL, payload TEXT NOT NULL
        )""",
        """CREATE TABLE intents (
            workflow_id TEXT NOT NULL REFERENCES workflows(id), operation_id TEXT NOT NULL,
            payload TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY (workflow_id, operation_id)
        )""",
        """CREATE TABLE attempts (
            workflow_id TEXT NOT NULL, operation_id TEXT NOT NULL, attempt INTEGER NOT NULL,
            dispatched_at TEXT NOT NULL, outcome TEXT,
            PRIMARY KEY (workflow_id, operation_id, attempt),
            FOREIGN KEY (workflow_id, operation_id) REFERENCES intents(workflow_id, operation_id)
        )""",
        """CREATE TABLE artifact_observations (
            evidence_sequence INTEGER PRIMARY KEY REFERENCES evidence(sequence), artifact TEXT
        )""",
        """CREATE TABLE checkpoints (
            sequence INTEGER PRIMARY KEY, workflow_id TEXT NOT NULL REFERENCES workflows(id),
            snapshot TEXT NOT NULL, attempt_state TEXT NOT NULL, created_at TEXT NOT NULL
        )""",
    ),
    (
        """CREATE TABLE verifications (
            workflow_id TEXT NOT NULL, operation_id TEXT NOT NULL, attempt INTEGER NOT NULL,
            payload TEXT NOT NULL, PRIMARY KEY (workflow_id, operation_id, attempt),
            FOREIGN KEY (workflow_id, operation_id, attempt)
                REFERENCES attempts(workflow_id, operation_id, attempt)
        )""",
    ),
)

SCHEMA_VERSION = len(MIGRATIONS)


def migrate(connection: sqlite3.Connection) -> None:
    application_id = connection.execute("PRAGMA application_id").fetchone()[0]
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if application_id != APPLICATION_ID:
        if application_id or version or connection.execute("SELECT 1 FROM sqlite_master").fetchone():
            raise ValueError("database is not a PPAE runtime state database")
        connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    if version > SCHEMA_VERSION:
        raise ValueError(f"unsupported runtime state schema version {version}")
    for next_version, statements in enumerate(MIGRATIONS[version:], start=version + 1):
        for statement in statements:
            connection.execute(statement)
        connection.execute(f"PRAGMA user_version = {next_version}")
