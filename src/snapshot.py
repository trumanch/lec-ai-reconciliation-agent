import hashlib
import json

from src.database import (
    get_connection,
    get_snapshot_hash,
    set_snapshot_hash,
    create_conflict,
    log_decision,
)

from src.feed import load_snapshot


def calculate_snapshot_hash(snapshot):
    """
    Calculate a stable hash of the warehouse snapshot.

    If the hash is identical to the previous run,
    the agent can skip scanning the snapshot entirely.
    """
    encoded_snapshot = json.dumps(
        snapshot,
        sort_keys=True,
    ).encode("utf-8")

    return hashlib.sha256(
        encoded_snapshot
    ).hexdigest()


def record_to_dict(record):
    return {
        "id": record["id"],
        "name": record["name"],
        "status": record["status"],
        "version": record["version"],
        "dirty": record["dirty"],
    }


def reconcile_snapshot():
    snapshot = load_snapshot()

    current_hash = calculate_snapshot_hash(snapshot)
    previous_hash = get_snapshot_hash()

    # --------------------------------------------------
    # DECISION 1:
    # Snapshot is identical to the previous one.
    # Avoid scanning any records.
    # --------------------------------------------------
    if previous_hash == current_hash:
        print("Snapshot unchanged -> SKIP")
        return False

    if previous_hash is None:
        print("Initial warehouse snapshot detected.")
    else:
        print("New warehouse snapshot detected.")

    print("Reconciling warehouse snapshot...")

    conn = get_connection()

    created = 0
    updated = 0
    skipped = 0
    conflicts = 0

    pending_decisions = []
    pending_conflicts = []

    for snapshot_record in snapshot:
        record_id = snapshot_record["id"]

        existing = conn.execute(
            """
            SELECT *
            FROM records
            WHERE id = ?
            """,
            (record_id,),
        ).fetchone()

        # --------------------------------------------------
        # DECISION 2:
        # Warehouse record does not exist locally.
        # Accept it.
        # --------------------------------------------------
        if existing is None:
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
                    snapshot_record["name"],
                    snapshot_record["status"],
                    snapshot_record["version"],
                ),
            )

            pending_decisions.append(
                {
                    "event_id": None,
                    "record_id": record_id,
                    "decision": "SNAPSHOT_CREATE",
                    "reason": (
                        "Record exists in the warehouse "
                        "snapshot but not in local state."
                    ),
                }
            )

            created += 1
            continue

        same_data = (
            existing["name"] == snapshot_record["name"]
            and existing["status"] == snapshot_record["status"]
        )

        same_version = (
            existing["version"]
            == snapshot_record["version"]
        )

        # --------------------------------------------------
        # DECISION 3:
        # Local state was intentionally modified.
        # Never silently overwrite it.
        # --------------------------------------------------
        if existing["dirty"]:
            # Interesting case:
            # local change is now confirmed by warehouse.
            if same_data and same_version:
                conn.execute(
                    """
                    UPDATE records
                    SET dirty = 0
                    WHERE id = ?
                    """,
                    (record_id,),
                )

                pending_decisions.append(
                    {
                        "event_id": None,
                        "record_id": record_id,
                        "decision": "SNAPSHOT_CONFIRMED_LOCAL",
                        "reason": (
                            "Warehouse snapshot now matches "
                            "the locally modified record."
                        ),
                    }
                )

                updated += 1
                continue

            # Local and warehouse disagree.
            pending_conflicts.append(
                {
                    "record_id": record_id,
                    "event_id": None,
                    "conflict_type": "snapshot_local_modified",
                    "local_data": json.dumps(
                        record_to_dict(existing)
                    ),
                    "feed_data": json.dumps(
                        snapshot_record
                    ),
                }
            )

            pending_decisions.append(
                {
                    "event_id": None,
                    "record_id": record_id,
                    "decision": "MANUAL_REVIEW",
                    "reason": (
                        "Warehouse snapshot differs from "
                        "a locally modified record."
                    ),
                }
            )

            print(
                f"CONFLICT snapshot record {record_id} "
                f"-> local record is dirty"
            )

            conflicts += 1
            continue

        # --------------------------------------------------
        # DECISION 4:
        # Snapshot contains an older version.
        #
        # This can happen because incremental events may
        # have already moved local state ahead of the
        # daily snapshot.
        # --------------------------------------------------
        if snapshot_record["version"] < existing["version"]:
            print(
                f"SKIP snapshot record {record_id} "
                f"-> stale snapshot "
                f"(snapshot v{snapshot_record['version']}, "
                f"local v{existing['version']})"
            )

            pending_decisions.append(
                {
                    "event_id": None,
                    "record_id": record_id,
                    "decision": "SKIP_STALE_SNAPSHOT",
                    "reason": (
                        f"Snapshot version "
                        f"{snapshot_record['version']} "
                        f"is older than local version "
                        f"{existing['version']}."
                    ),
                }
            )

            skipped += 1
            continue

        # --------------------------------------------------
        # DECISION 5:
        # Same version and same content.
        # Nothing to do.
        # --------------------------------------------------
        if same_version and same_data:
            skipped += 1
            continue

        # --------------------------------------------------
        # DECISION 6:
        # Same version but different content.
        #
        # Versions claim the records are equivalent,
        # but the actual data disagrees.
        # This is inconsistent and should not be
        # automatically resolved.
        # --------------------------------------------------
        if same_version and not same_data:
            pending_conflicts.append(
                {
                    "record_id": record_id,
                    "event_id": None,
                    "conflict_type": (
                        "same_version_different_data"
                    ),
                    "local_data": json.dumps(
                        record_to_dict(existing)
                    ),
                    "feed_data": json.dumps(
                        snapshot_record
                    ),
                }
            )

            pending_decisions.append(
                {
                    "event_id": None,
                    "record_id": record_id,
                    "decision": "MANUAL_REVIEW",
                    "reason": (
                        "Local state and snapshot have "
                        "the same version but different data."
                    ),
                }
            )

            print(
                f"CONFLICT snapshot record {record_id} "
                f"-> same version, different data"
            )

            conflicts += 1
            continue

        # --------------------------------------------------
        # DECISION 7:
        # Snapshot has a newer version.
        # Accept warehouse state.
        # --------------------------------------------------
        if snapshot_record["version"] > existing["version"]:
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
                    snapshot_record["name"],
                    snapshot_record["status"],
                    snapshot_record["version"],
                    record_id,
                ),
            )

            pending_decisions.append(
                {
                    "event_id": None,
                    "record_id": record_id,
                    "decision": "ACCEPT_SNAPSHOT",
                    "reason": (
                        f"Snapshot version "
                        f"{snapshot_record['version']} "
                        f"is newer than local version "
                        f"{existing['version']}."
                    ),
                }
            )

            print(
                f"UPDATE snapshot record {record_id}: "
                f"version {existing['version']} "
                f"-> {snapshot_record['version']}"
            )

            updated += 1
            continue

        skipped += 1

    conn.commit()
    conn.close()

    # Store conflicts after the main transaction is closed.
    for conflict in pending_conflicts:
        create_conflict(
            record_id=conflict["record_id"],
            event_id=conflict["event_id"],
            conflict_type=conflict["conflict_type"],
            local_data=conflict["local_data"],
            feed_data=conflict["feed_data"],
        )

    # Store the agent's reasoning.
    for decision in pending_decisions:
        log_decision(
            event_id=decision["event_id"],
            record_id=decision["record_id"],
            decision=decision["decision"],
            reason=decision["reason"],
        )

    set_snapshot_hash(current_hash)

    print()
    print("Snapshot reconciliation complete.")
    print(f"Created: {created}")
    print(f"Updated: {updated}")
    print(f"Skipped: {skipped}")
    print(f"Conflicts: {conflicts}")

    return True