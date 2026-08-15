import sqlite3
from pathlib import Path


DB_PATH = Path("data/state.db")


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    return conn


def initialise_database():
    conn = get_connection()
    cursor = conn.cursor()

    # Main local state.
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            status TEXT NOT NULL,
            version INTEGER NOT NULL,
            dirty INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    # Persistent reconciliation checkpoint.
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS reconciliation_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            last_event_id INTEGER NOT NULL DEFAULT 0,
            snapshot_hash TEXT
        )
        """
    )

    # Conflicts that require manual review.
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS conflicts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER NOT NULL,
            event_id INTEGER,
            conflict_type TEXT NOT NULL,
            local_data TEXT,
            feed_data TEXT,
            status TEXT NOT NULL DEFAULT 'manual_review',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # Audit trail explaining every important agent decision.
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS decision_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            record_id INTEGER,
            decision TEXT NOT NULL,
            reason TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cursor.execute(
        """
        INSERT OR IGNORE INTO reconciliation_state (
            id,
            last_event_id,
            snapshot_hash
        )
        VALUES (1, 0, NULL)
        """
    )

    conn.commit()
    conn.close()


def get_last_event_id():
    conn = get_connection()

    row = conn.execute(
        """
        SELECT last_event_id
        FROM reconciliation_state
        WHERE id = 1
        """
    ).fetchone()

    conn.close()

    return row["last_event_id"]


def set_last_event_id(event_id):
    conn = get_connection()

    conn.execute(
        """
        UPDATE reconciliation_state
        SET last_event_id = ?
        WHERE id = 1
        """,
        (event_id,),
    )

    conn.commit()
    conn.close()


def get_snapshot_hash():
    conn = get_connection()

    row = conn.execute(
        """
        SELECT snapshot_hash
        FROM reconciliation_state
        WHERE id = 1
        """
    ).fetchone()

    conn.close()

    return row["snapshot_hash"]


def set_snapshot_hash(snapshot_hash):
    conn = get_connection()

    conn.execute(
        """
        UPDATE reconciliation_state
        SET snapshot_hash = ?
        WHERE id = 1
        """,
        (snapshot_hash,),
    )

    conn.commit()
    conn.close()


def get_record(record_id):
    conn = get_connection()

    row = conn.execute(
        """
        SELECT *
        FROM records
        WHERE id = ?
        """,
        (record_id,),
    ).fetchone()

    conn.close()

    return row


def create_conflict(
    record_id,
    event_id,
    conflict_type,
    local_data,
    feed_data,
):
    conn = get_connection()

    conn.execute(
        """
        INSERT INTO conflicts (
            record_id,
            event_id,
            conflict_type,
            local_data,
            feed_data,
            status
        )
        VALUES (?, ?, ?, ?, ?, 'manual_review')
        """,
        (
            record_id,
            event_id,
            conflict_type,
            local_data,
            feed_data,
        ),
    )

    conn.commit()
    conn.close()


def log_decision(
    event_id,
    record_id,
    decision,
    reason,
):
    conn = get_connection()

    conn.execute(
        """
        INSERT INTO decision_log (
            event_id,
            record_id,
            decision,
            reason
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            event_id,
            record_id,
            decision,
            reason,
        ),
    )

    conn.commit()
    conn.close()


def mark_record_dirty(record_id):
    conn = get_connection()

    conn.execute(
        """
        UPDATE records
        SET dirty = 1
        WHERE id = ?
        """,
        (record_id,),
    )

    conn.commit()
    conn.close()