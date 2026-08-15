import argparse

from src.database import (
    get_connection,
    initialise_database,
)


def show_summary():
    conn = get_connection()

    state = conn.execute(
        """
        SELECT
            last_event_id,
            snapshot_hash
        FROM reconciliation_state
        WHERE id = 1
        """
    ).fetchone()

    record_count = conn.execute(
        """
        SELECT COUNT(*) AS count
        FROM records
        """
    ).fetchone()["count"]

    dirty_count = conn.execute(
        """
        SELECT COUNT(*) AS count
        FROM records
        WHERE dirty = 1
        """
    ).fetchone()["count"]

    conflict_count = conn.execute(
        """
        SELECT COUNT(*) AS count
        FROM conflicts
        WHERE status = 'manual_review'
        """
    ).fetchone()["count"]

    decision_count = conn.execute(
        """
        SELECT COUNT(*) AS count
        FROM decision_log
        """
    ).fetchone()["count"]

    conn.close()

    snapshot_hash = state["snapshot_hash"]

    if snapshot_hash:
        snapshot_hash = snapshot_hash[:12] + "..."
    else:
        snapshot_hash = "None"

    print()
    print("AGENT STATE SUMMARY")
    print()

    print(
        f"Last processed event : "
        f"{state['last_event_id']}"
    )

    print(
        f"Snapshot hash        : "
        f"{snapshot_hash}"
    )

    print(
        f"Local records        : "
        f"{record_count}"
    )

    print(
        f"Dirty records        : "
        f"{dirty_count}"
    )

    print(
        f"Open conflicts       : "
        f"{conflict_count}"
    )

    print(
        f"Decision log entries : "
        f"{decision_count}"
    )

    print()


def show_records():
    conn = get_connection()

    rows = conn.execute(
        """
        SELECT
            id,
            name,
            status,
            version,
            dirty
        FROM records
        ORDER BY id
        """
    ).fetchall()

    conn.close()

    print()
    print("LOCAL RECORDS")
    print()

    if not rows:
        print("No local records.")
        print()
        return

    for row in rows:
        print(
            f"Record {row['id']}"
        )
        print(
            f"  Name    : {row['name']}"
        )
        print(
            f"  Status  : {row['status']}"
        )
        print(
            f"  Version : {row['version']}"
        )
        print(
            f"  Dirty   : {bool(row['dirty'])}"
        )
        print()


def show_conflicts():
    conn = get_connection()

    rows = conn.execute(
        """
        SELECT
            id,
            record_id,
            event_id,
            conflict_type,
            local_data,
            feed_data,
            status,
            created_at
        FROM conflicts
        ORDER BY id
        """
    ).fetchall()

    conn.close()

    print()
    print("CONFLICTS")
    print()

    if not rows:
        print("No conflicts.")
        print()
        return

    for row in rows:
        print(
            f"Conflict #{row['id']}"
        )

        print(
            f"  Record ID : "
            f"{row['record_id']}"
        )

        print(
            f"  Event ID  : "
            f"{row['event_id']}"
        )

        print(
            f"  Type      : "
            f"{row['conflict_type']}"
        )

        print(
            f"  Status    : "
            f"{row['status']}"
        )

        print(
            f"  Local     : "
            f"{row['local_data']}"
        )

        print(
            f"  Feed      : "
            f"{row['feed_data']}"
        )

        print(
            f"  Created   : "
            f"{row['created_at']}"
        )

        print()


def show_decisions():
    conn = get_connection()

    rows = conn.execute(
        """
        SELECT
            id,
            event_id,
            record_id,
            decision,
            reason,
            created_at
        FROM decision_log
        ORDER BY id
        """
    ).fetchall()

    conn.close()

    print()
    print("DECISION LOG")
    print()

    if not rows:
        print("No decisions recorded.")
        print()
        return

    for row in rows:
        print(
            f"Decision #{row['id']}"
        )

        print(
            f"  Event ID  : "
            f"{row['event_id']}"
        )

        print(
            f"  Record ID : "
            f"{row['record_id']}"
        )

        print(
            f"  Decision  : "
            f"{row['decision']}"
        )

        print(
            f"  Reason    : "
            f"{row['reason']}"
        )

        print(
            f"  Created   : "
            f"{row['created_at']}"
        )

        print()


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Inspect the reconciliation "
            "agent persistent state."
        )
    )

    parser.add_argument(
        "view",
        nargs="?",
        default="all",
        choices=[
            "all",
            "summary",
            "records",
            "conflicts",
            "decisions",
        ],
    )

    args = parser.parse_args()

    initialise_database()

    if args.view == "summary":
        show_summary()

    elif args.view == "records":
        show_records()

    elif args.view == "conflicts":
        show_conflicts()

    elif args.view == "decisions":
        show_decisions()

    else:
        show_summary()
        show_records()
        show_conflicts()
        show_decisions()


if __name__ == "__main__":
    main()