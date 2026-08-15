import json

import pytest

import src.database as database
import src.feed as feed

from src.database import (
    get_connection,
    get_last_event_id,
    initialise_database,
)

from src.reconciler import reconcile


@pytest.fixture
def isolated_environment(tmp_path, monkeypatch):
    """
    Every test gets:
    - its own SQLite database
    - its own snapshot.json
    - its own events.json

    The real project data/state.db is never touched.
    """

    test_db = tmp_path / "state.db"
    test_snapshot = tmp_path / "snapshot.json"
    test_events = tmp_path / "events.json"

    monkeypatch.setattr(
        database,
        "DB_PATH",
        test_db,
    )

    monkeypatch.setattr(
        feed,
        "SNAPSHOT_PATH",
        test_snapshot,
    )

    monkeypatch.setattr(
        feed,
        "EVENTS_PATH",
        test_events,
    )

    return {
        "db": test_db,
        "snapshot": test_snapshot,
        "events": test_events,
    }


def write_json(path, data):
    with open(
        path,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            data,
            file,
            indent=2,
        )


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


def get_decisions():
    conn = get_connection()

    rows = conn.execute(
        """
        SELECT *
        FROM decision_log
        ORDER BY id
        """
    ).fetchall()

    conn.close()

    return rows


def get_conflicts():
    conn = get_connection()

    rows = conn.execute(
        """
        SELECT *
        FROM conflicts
        ORDER BY id
        """
    ).fetchall()

    conn.close()

    return rows


# ---------------------------------------------------------
# TEST 1
# First run should load snapshot and process new events.
# ---------------------------------------------------------

def test_first_run_processes_snapshot_and_events(
    isolated_environment,
):
    snapshot = [
        {
            "id": 1,
            "name": "Alice",
            "status": "active",
            "version": 1,
        },
        {
            "id": 2,
            "name": "Bob",
            "status": "active",
            "version": 1,
        },
    ]

    events = [
        {
            "event_id": 1,
            "type": "update",
            "record_id": 1,
            "data": {
                "name": "Alice",
                "status": "inactive",
                "version": 2,
            },
        }
    ]

    write_json(
        isolated_environment["snapshot"],
        snapshot,
    )

    write_json(
        isolated_environment["events"],
        events,
    )

    initialise_database()

    reconcile()

    alice = get_record(1)

    assert alice is not None
    assert alice["status"] == "inactive"
    assert alice["version"] == 2

    assert get_last_event_id() == 1


# ---------------------------------------------------------
# TEST 2
# Second identical run must perform no additional work.
# ---------------------------------------------------------

def test_second_run_is_no_op(
    isolated_environment,
):
    snapshot = [
        {
            "id": 1,
            "name": "Alice",
            "status": "active",
            "version": 1,
        }
    ]

    events = [
        {
            "event_id": 1,
            "type": "update",
            "record_id": 1,
            "data": {
                "name": "Alice",
                "status": "inactive",
                "version": 2,
            },
        }
    ]

    write_json(
        isolated_environment["snapshot"],
        snapshot,
    )

    write_json(
        isolated_environment["events"],
        events,
    )

    initialise_database()

    # First run performs actual work.
    reconcile()

    decisions_after_first_run = len(
        get_decisions()
    )

    last_event_after_first_run = (
        get_last_event_id()
    )

    # Same snapshot and same events.
    reconcile()

    decisions_after_second_run = len(
        get_decisions()
    )

    last_event_after_second_run = (
        get_last_event_id()
    )

    # No additional event decisions should be created.
    assert (
        decisions_after_first_run
        == decisions_after_second_run
    )

    assert (
        last_event_after_first_run
        == last_event_after_second_run
    )

    assert last_event_after_second_run == 1


# ---------------------------------------------------------
# TEST 3
# A newer feed version should replace local state.
# ---------------------------------------------------------

def test_newer_event_updates_record(
    isolated_environment,
):
    snapshot = [
        {
            "id": 1,
            "name": "Alice",
            "status": "active",
            "version": 1,
        }
    ]

    events = [
        {
            "event_id": 1,
            "type": "update",
            "record_id": 1,
            "data": {
                "name": "Alice",
                "status": "suspended",
                "version": 2,
            },
        }
    ]

    write_json(
        isolated_environment["snapshot"],
        snapshot,
    )

    write_json(
        isolated_environment["events"],
        events,
    )

    initialise_database()

    reconcile()

    record = get_record(1)

    assert record["status"] == "suspended"
    assert record["version"] == 2

    decisions = get_decisions()

    event_decisions = [
        row
        for row in decisions
        if row["event_id"] == 1
    ]

    assert len(event_decisions) == 1

    assert (
        event_decisions[0]["decision"]
        == "ACCEPT_FEED"
    )


# ---------------------------------------------------------
# TEST 4
# An out-of-order stale event must never roll state back.
# ---------------------------------------------------------

def test_stale_event_is_skipped(
    isolated_environment,
):
    snapshot = [
        {
            "id": 1,
            "name": "Alice",
            "status": "active",
            "version": 3,
        }
    ]

    events = [
        {
            "event_id": 1,
            "type": "update",
            "record_id": 1,
            "data": {
                "name": "Alice",
                "status": "inactive",
                "version": 2,
            },
        }
    ]

    write_json(
        isolated_environment["snapshot"],
        snapshot,
    )

    write_json(
        isolated_environment["events"],
        events,
    )

    initialise_database()

    reconcile()

    record = get_record(1)

    # Version 3 must not be replaced by version 2.
    assert record["version"] == 3
    assert record["status"] == "active"

    decisions = get_decisions()

    event_decisions = [
        row
        for row in decisions
        if row["event_id"] == 1
    ]

    assert len(event_decisions) == 1

    assert (
        event_decisions[0]["decision"]
        == "SKIP_STALE"
    )


# ---------------------------------------------------------
# TEST 5
# Local + feed modification should become manual review.
# ---------------------------------------------------------

def test_conflict_is_flagged_for_manual_review(
    isolated_environment,
):
    snapshot = [
        {
            "id": 2,
            "name": "Bob",
            "status": "active",
            "version": 1,
        }
    ]

    # Start with no events.
    write_json(
        isolated_environment["snapshot"],
        snapshot,
    )

    write_json(
        isolated_environment["events"],
        [],
    )

    initialise_database()

    # Initial snapshot load.
    reconcile()

    # Simulate a local modification.
    conn = get_connection()

    conn.execute(
        """
        UPDATE records
        SET
            status = 'inactive',
            dirty = 1
        WHERE id = 2
        """
    )

    conn.commit()
    conn.close()

    # Warehouse now modifies the same record.
    events = [
        {
            "event_id": 1,
            "type": "update",
            "record_id": 2,
            "data": {
                "name": "Bob",
                "status": "suspended",
                "version": 2,
            },
        }
    ]

    write_json(
        isolated_environment["events"],
        events,
    )

    reconcile()

    record = get_record(2)

    # Local value must NOT be silently overwritten.
    assert record["status"] == "inactive"
    assert record["dirty"] == 1

    conflicts = get_conflicts()

    assert len(conflicts) == 1

    assert (
        conflicts[0]["status"]
        == "manual_review"
    )

    assert (
        conflicts[0]["conflict_type"]
        == "local_and_feed_modified"
    )

    decisions = get_decisions()

    manual_review_decisions = [
        row
        for row in decisions
        if (
            row["event_id"] == 1
            and row["decision"]
            == "MANUAL_REVIEW"
        )
    ]

    assert len(
        manual_review_decisions
    ) == 1

    assert get_last_event_id() == 1