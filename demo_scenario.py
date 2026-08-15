import json
from pathlib import Path

from src.database import (
    get_connection,
    initialise_database,
)

from src.reconciler import reconcile


DATA_DIR = Path("data")

SNAPSHOT_PATH = DATA_DIR / "snapshot.json"
EVENTS_PATH = DATA_DIR / "events.json"
DB_PATH = DATA_DIR / "state.db"


INITIAL_SNAPSHOT = [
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
    {
        "id": 3,
        "name": "Charlie",
        "status": "inactive",
        "version": 1,
    },
]


INITIAL_EVENTS = [
    {
        "event_id": 1,
        "type": "update",
        "record_id": 1,
        "data": {
            "name": "Alice",
            "status": "inactive",
            "version": 2,
        },
    },
    {
        "event_id": 2,
        "type": "create",
        "record_id": 4,
        "data": {
            "name": "Diana",
            "status": "active",
            "version": 1,
        },
    },
    {
        "event_id": 3,
        "type": "delete",
        "record_id": 3,
    },
]


CONFLICT_EVENT = {
    "event_id": 4,
    "type": "update",
    "record_id": 2,
    "data": {
        "name": "Bob",
        "status": "suspended",
        "version": 2,
    },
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


def reset_demo():
    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if DB_PATH.exists():
        DB_PATH.unlink()

    write_json(
        SNAPSHOT_PATH,
        INITIAL_SNAPSHOT,
    )

    write_json(
        EVENTS_PATH,
        INITIAL_EVENTS,
    )

    initialise_database()


def simulate_local_change():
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


def add_conflict_event():
    events = (
        INITIAL_EVENTS
        + [CONFLICT_EVENT]
    )

    write_json(
        EVENTS_PATH,
        events,
    )


def show_final_state():
    conn = get_connection()

    bob = conn.execute(
        """
        SELECT *
        FROM records
        WHERE id = 2
        """
    ).fetchone()

    conflicts = conn.execute(
        """
        SELECT *
        FROM conflicts
        ORDER BY id
        """
    ).fetchall()

    decisions = conn.execute(
        """
        SELECT *
        FROM decision_log
        ORDER BY id
        """
    ).fetchall()

    conn.close()

    print()
    print("FINAL STATE")
    print()

    print(
        f"Bob status : {bob['status']}"
    )

    print(
        f"Bob dirty  : {bool(bob['dirty'])}"
    )

    print(
        f"Conflicts  : {len(conflicts)}"
    )

    print(
        f"Decisions  : {len(decisions)}"
    )

    print()


def main():
    print()
    print("LEC AI RECONCILIATION DEMO")
    print()

    print("DEMO 1 - FIRST RECONCILIATION")
    print(
        "Snapshot plus three incremental events."
    )
    print()

    reset_demo()

    reconcile()

    input(
        "Press Enter for the second run..."
    )

    print()
    print("DEMO 2 - IDENTICAL SECOND RUN")
    print(
        "No snapshot changes and no new events."
    )
    print()

    reconcile()

    input(
        "Press Enter to create a conflict..."
    )

    print()
    print("DEMO 3 - CONFLICT SCENARIO")
    print()

    print(
        "Simulating a local modification of Bob..."
    )

    simulate_local_change()

    print(
        "Local Bob:"
    )
    print(
        "  status = inactive"
    )
    print(
        "  dirty  = True"
    )

    print()
    print(
        "Warehouse now sends another "
        "update for Bob:"
    )
    print(
        "  status  = suspended"
    )
    print(
        "  version = 2"
    )
    print()

    add_conflict_event()

    reconcile()

    show_final_state()

    print("DEMO COMPLETE")
    print()


if __name__ == "__main__":
    main()