import json

from src.database import (
    get_connection,
    get_last_event_id,
    set_last_event_id,
    get_record,
    create_conflict,
    log_decision,
)

from src.feed import get_events_after
from src.snapshot import reconcile_snapshot


def record_to_dict(record):
    if record is None:
        return None

    return {
        "id": record["id"],
        "name": record["name"],
        "status": record["status"],
        "version": record["version"],
        "dirty": record["dirty"],
    }


def handle_create(event):
    record_id = event["record_id"]
    incoming = event["data"]

    existing = get_record(record_id)

    if existing is not None:
        print(
            f"SKIP CREATE {record_id} -> "
            f"record already exists"
        )

        log_decision(
            event_id=event["event_id"],
            record_id=record_id,
            decision="SKIP_CREATE",
            reason=(
                "Create event ignored because "
                "record already exists locally."
            ),
        )

        return "skipped"

    conn = get_connection()

    conn.execute(
        """
        INSERT INTO records (
            id,
            name,
            status,
            version,
            dirty
        )
        VALUES (?, ?, ?, ?, 0)
        """,
        (
            record_id,
            incoming["name"],
            incoming["status"],
            incoming["version"],
        ),
    )

    conn.commit()
    conn.close()

    print(f"CREATE record {record_id}")

    log_decision(
        event_id=event["event_id"],
        record_id=record_id,
        decision="CREATE",
        reason=(
            "Record did not exist locally, "
            "so the feed record was created."
        ),
    )

    return "updated"


def handle_update(event):
    record_id = event["record_id"]
    incoming = event["data"]

    existing = get_record(record_id)

    if existing is None:
        print(
            f"CONFLICT record {record_id}: "
            f"feed wants to update a missing local record"
        )

        create_conflict(
            record_id=record_id,
            event_id=event["event_id"],
            conflict_type="update_missing_local_record",
            local_data="null",
            feed_data=json.dumps(incoming),
        )

        log_decision(
            event_id=event["event_id"],
            record_id=record_id,
            decision="MANUAL_REVIEW",
            reason=(
                "Feed attempted to update a record "
                "that does not exist locally."
            ),
        )

        return "conflict"

    if existing["dirty"]:
        print()
        print(f"CONFLICT record {record_id}")
        print(
            "Local record was modified and the feed "
            "also contains a modification."
        )
        print("Decision: MANUAL_REVIEW")
        print()

        create_conflict(
            record_id=record_id,
            event_id=event["event_id"],
            conflict_type="local_and_feed_modified",
            local_data=json.dumps(
                record_to_dict(existing)
            ),
            feed_data=json.dumps(incoming),
        )

        log_decision(
            event_id=event["event_id"],
            record_id=record_id,
            decision="MANUAL_REVIEW",
            reason=(
                "Local record and feed "
                "were both modified."
            ),
        )

        return "conflict"

    if incoming["version"] < existing["version"]:
        print(
            f"SKIP UPDATE {record_id} -> stale event "
            f"(incoming v{incoming['version']}, "
            f"local v{existing['version']})"
        )

        log_decision(
            event_id=event["event_id"],
            record_id=record_id,
            decision="SKIP_STALE",
            reason=(
                f"Incoming version {incoming['version']} "
                f"is older than local version "
                f"{existing['version']}."
            ),
        )

        return "skipped"

    if incoming["version"] == existing["version"]:
        print(
            f"SKIP UPDATE {record_id} -> "
            f"version already applied"
        )

        log_decision(
            event_id=event["event_id"],
            record_id=record_id,
            decision="SKIP_DUPLICATE",
            reason=(
                "Incoming version already exists locally."
            ),
        )

        return "skipped"

    same_data = (
        existing["name"] == incoming["name"]
        and existing["status"] == incoming["status"]
    )

    if same_data:
        print(
            f"SKIP UPDATE {record_id} -> data unchanged"
        )

        log_decision(
            event_id=event["event_id"],
            record_id=record_id,
            decision="SKIP_UNCHANGED",
            reason=(
                "Incoming record contains "
                "no data changes."
            ),
        )

        return "skipped"

    conn = get_connection()

    conn.execute(
        """
        UPDATE records
        SET
            name = ?,
            status = ?,
            version = ?,
            dirty = 0
        WHERE id = ?
        """,
        (
            incoming["name"],
            incoming["status"],
            incoming["version"],
            record_id,
        ),
    )

    conn.commit()
    conn.close()

    print(
        f"UPDATE record {record_id}: "
        f"version {existing['version']} "
        f"-> {incoming['version']}"
    )

    log_decision(
        event_id=event["event_id"],
        record_id=record_id,
        decision="ACCEPT_FEED",
        reason=(
            f"Feed version {incoming['version']} "
            f"is newer than local version "
            f"{existing['version']}."
        ),
    )

    return "updated"


def handle_delete(event):
    record_id = event["record_id"]

    existing = get_record(record_id)

    if existing is None:
        print(
            f"SKIP DELETE {record_id} -> already absent"
        )

        log_decision(
            event_id=event["event_id"],
            record_id=record_id,
            decision="SKIP_DELETE",
            reason=(
                "Delete event ignored because "
                "record is already absent locally."
            ),
        )

        return "skipped"

    if existing["dirty"]:
        print()
        print(f"CONFLICT record {record_id}")
        print(
            "Feed wants to delete a locally "
            "modified record."
        )
        print("Decision: MANUAL_REVIEW")
        print()

        create_conflict(
            record_id=record_id,
            event_id=event["event_id"],
            conflict_type="delete_local_modified",
            local_data=json.dumps(
                record_to_dict(existing)
            ),
            feed_data=json.dumps(
                {
                    "action": "delete"
                }
            ),
        )

        log_decision(
            event_id=event["event_id"],
            record_id=record_id,
            decision="MANUAL_REVIEW",
            reason=(
                "Feed requested deletion of "
                "a locally modified record."
            ),
        )

        return "conflict"

    conn = get_connection()

    conn.execute(
        """
        DELETE FROM records
        WHERE id = ?
        """,
        (record_id,),
    )

    conn.commit()
    conn.close()

    print(f"DELETE record {record_id}")

    log_decision(
        event_id=event["event_id"],
        record_id=record_id,
        decision="DELETE",
        reason=(
            "Feed requested deletion and "
            "no local conflict was detected."
        ),
    )

    return "updated"


def apply_event(event):
    event_type = event["type"]

    if event_type == "create":
        return handle_create(event)

    if event_type == "update":
        return handle_update(event)

    if event_type == "delete":
        return handle_delete(event)

    print(
        f"Unknown event type: {event_type}"
    )

    log_decision(
        event_id=event["event_id"],
        record_id=event["record_id"],
        decision="SKIP_UNKNOWN_EVENT",
        reason=(
            f"Unsupported event type: {event_type}."
        ),
    )

    return "skipped"


def reconcile():
    print()
    print("RECONCILIATION AGENT")
    print()

    print("STEP 1 - SNAPSHOT CHECK")
    print()

    reconcile_snapshot()

    print()
    print("STEP 2 - EVENT CHECK")
    print()

    last_event_id = get_last_event_id()

    print(
        f"Last successfully processed event: "
        f"{last_event_id}"
    )

    new_events = get_events_after(
        last_event_id
    )

    if not new_events:
        print("No new events detected.")

        print()
        print("STEP 3 - RECONCILIATION")
        print()

        print("SKIP - no affected records.")

        print()
        print("Result:")
        print("Events processed : 0")
        print("Records updated  : 0")
        print("Conflicts        : 0")
        print()

        return

    print(
        f"{len(new_events)} new event(s) detected."
    )

    print()
    print("STEP 3 - SELECTIVE RECONCILIATION")
    print()

    updated = 0
    skipped = 0
    conflicts = 0

    for event in new_events:
        print(
            f"Event {event['event_id']} "
            f"({event['type'].upper()})"
        )

        result = apply_event(event)

        if result == "updated":
            updated += 1

        elif result == "skipped":
            skipped += 1

        elif result == "conflict":
            conflicts += 1

        set_last_event_id(
            event["event_id"]
        )

        print()

    print("RECONCILIATION COMPLETE")
    print()

    print(
        f"Events examined    : {len(new_events)}"
    )

    print(
        f"Records changed    : {updated}"
    )

    print(
        f"Operations skipped : {skipped}"
    )

    print(
        f"Conflicts flagged  : {conflicts}"
    )

    print()