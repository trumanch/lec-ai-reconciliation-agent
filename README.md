# Incremental State Reconciliation Agent

A small reconciliation agent that maintains a consistent local view of warehouse data by combining periodic full snapshots with incremental events.

The project focuses on efficient incremental processing, persistent state, conflict detection, auditability, and avoiding redundant work between runs.

## Problem

The warehouse provides:

* A full dataset snapshot periodically.
* Incremental events during the day:

  * `create`
  * `update`
  * `delete`

The agent must maintain an internal state while deciding:

* Whether the snapshot needs to be processed.
* Which events are new.
* Which records actually need updating.
* Which operations can be skipped.
* When incoming data is stale.
* When a conflict cannot safely be resolved automatically.

The key property of the system is that running it twice with no external changes causes the second run to perform almost no reconciliation work.

---

## Approach

The agent uses three main mechanisms.

### 1. Persistent event checkpoint

The ID of the last successfully handled event is stored in SQLite.

On each run the agent requests only events with:

```text
event_id > last_event_id
```

This prevents already reconciled events from being processed again.

### 2. Snapshot hashing

A SHA-256 hash of the latest warehouse snapshot is persisted.

If the next snapshot produces the same hash:

```text
Snapshot unchanged -> SKIP
```

The agent avoids scanning the snapshot records again.

### 3. Version-aware selective reconciliation

Records contain a version number.

For an incoming update:

```text
incoming version > local version
    -> accept feed

incoming version == local version
    -> skip duplicate

incoming version < local version
    -> skip stale event
```

Only affected records are examined and changed.

---

## Conflict handling

Local records can be marked as `dirty`, representing a modification that has not yet been reconciled with the warehouse.

If the warehouse also modifies the same record, the agent does not silently overwrite either side.

Example:

```text
Local Bob
status = inactive
dirty = true

Warehouse event
status = suspended
version = 2
```

The agent produces:

```text
CONFLICT record 2

Local record was modified and the feed
also contains a modification.

Decision: MANUAL_REVIEW
```

The local value remains unchanged and the conflict is persisted in the database for later review.

This is intentionally conservative: when both sources have changed, there is not enough information to determine safely which version represents the intended state.

---

## Decision audit log

Important reconciliation decisions are persisted in a `decision_log` table.

Examples include:

```text
ACCEPT_FEED
CREATE
DELETE
SKIP_STALE
SKIP_DUPLICATE
SKIP_UNCHANGED
MANUAL_REVIEW
```

Each entry stores both the decision and the reason behind it.

This makes reconciliation behaviour inspectable rather than leaving the reasoning only in terminal output.

---

## Project structure

```text
lec-ai-assessment/
│
├── data/
│   ├── events.json
│   └── snapshot.json
│
├── src/
│   ├── __init__.py
│   ├── database.py
│   ├── feed.py
│   ├── reconciler.py
│   └── snapshot.py
│
├── tests/
│   └── test_reconciliation.py
│
├── demo.py
├── demo_scenario.py
├── inspect_state.py
├── simulate_local_change.py
├── requirements.txt
├── README.md
└── .gitignore
```

`data/state.db` is created automatically at runtime and is intentionally excluded from Git.

---

## Requirements

* Python 3.10+
* SQLite, included with Python
* pytest, for automated tests

No external database or service is required.

---

## Installation

Clone the repository:

```bash
git clone https://github.com/trumanch/lec-ai-reconciliation-agent.git
cd lec-ai-reconciliation-agent
```

Create a virtual environment.

### Windows

```powershell
python -m venv .venv
.venv\Scripts\activate
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

---

## Run the agent

```bash
python demo.py
```

The first execution loads or reconciles the warehouse snapshot and processes all incremental events that have not previously been handled.

Example:

```text
RECONCILIATION AGENT

STEP 1 - SNAPSHOT CHECK

Initial warehouse snapshot detected.
Reconciling warehouse snapshot...

STEP 2 - EVENT CHECK

Last successfully processed event: 0
3 new event(s) detected.

STEP 3 - SELECTIVE RECONCILIATION

Event 1 (UPDATE)
UPDATE record 1: version 1 -> 2

Event 2 (CREATE)
CREATE record 4

Event 3 (DELETE)
DELETE record 3
```

Run the exact same command again:

```bash
python demo.py
```

With no new external changes, the agent performs almost no work:

```text
STEP 1 - SNAPSHOT CHECK

Snapshot unchanged -> SKIP

STEP 2 - EVENT CHECK

Last successfully processed event: 3
No new events detected.

STEP 3 - RECONCILIATION

SKIP - no affected records.

Result:
Events processed : 0
Records updated  : 0
Conflicts        : 0
```

---

## Reproducible demo

A complete demonstration is provided:

```bash
python demo_scenario.py
```

It walks through three scenarios.

### Demo 1 — Initial reconciliation

The agent:

* Processes the initial warehouse snapshot.
* Applies an update.
* Creates a new record.
* Deletes a record.
* Persists the event checkpoint.

### Demo 2 — Immediate second run

Nothing has changed externally.

The agent detects:

```text
Snapshot unchanged -> SKIP
No new events detected.
SKIP - no affected records.
```

No records are unnecessarily recomputed.

### Demo 3 — Real conflict

The demo modifies Bob locally and marks the record as dirty.

The warehouse then sends a different update for Bob.

The agent detects that both sources changed and chooses:

```text
MANUAL_REVIEW
```

rather than silently overwriting local state.

---

## Inspect persistent state

The project includes a small inspection CLI.

### Summary

```bash
python inspect_state.py summary
```

Example:

```text
AGENT STATE SUMMARY

Last processed event : 4
Snapshot hash        : c09ff9c9c079...
Local records        : 3
Dirty records        : 1
Open conflicts       : 1
Decision log entries : 7
```

### Records

```bash
python inspect_state.py records
```

### Conflicts

```bash
python inspect_state.py conflicts
```

### Decision log

```bash
python inspect_state.py decisions
```

---

## Tests

Run:

```bash
python -m pytest -v
```

The test suite covers five core behaviours:

1. Initial snapshot and event processing.
2. A second identical run performs no additional reconciliation work.
3. A newer feed version updates local state.
4. A stale event cannot roll local state backwards.
5. Concurrent local and feed modifications are flagged for manual review.

Expected result:

```text
5 passed
```

Each test uses an isolated temporary SQLite database and temporary feed files, so the demo state in `data/state.db` is not modified by the test suite.

---

## Data model

### `records`

Stores the current internal state.

Important fields:

```text
id
name
status
version
dirty
```

`dirty = 1` indicates that the record has been modified locally.

### `reconciliation_state`

Stores reconciliation metadata:

```text
last_event_id
snapshot_hash
```

This state survives between executions.

### `conflicts`

Stores inconsistencies that require manual review.

Examples:

```text
local_and_feed_modified
delete_local_modified
same_version_different_data
update_missing_local_record
```

### `decision_log`

Provides an audit trail of reconciliation decisions and their explanations.

---

## Important edge cases

### Stale incremental event

If local state is version 5 and a delayed event arrives containing version 4:

```text
incoming v4
local v5

Decision: SKIP_STALE
```

The local record is never rolled backwards.

### Duplicate event

If an incoming record has the same version as local state:

```text
Decision: SKIP_DUPLICATE
```

### Stale daily snapshot

Incremental events may move the local model ahead of the most recent full snapshot.

If:

```text
local version = 5
snapshot version = 4
```

the agent keeps the newer local state rather than reverting it.

### Same version, different data

If the version numbers match but the actual values differ, the version metadata cannot be trusted enough to resolve the inconsistency automatically.

The record is flagged for:

```text
MANUAL_REVIEW
```

---

## Design decisions

### Why SQLite?

SQLite gives the agent durable state without requiring external infrastructure.

For this assessment it provides:

* persistence between executions;
* transactions;
* structured conflict storage;
* structured audit logs;
* easy local reproduction.

It also keeps the implementation intentionally small.

### Why event IDs and record versions?

They solve different problems.

`event_id` tracks progress through the event stream:

```text
What events have I already processed?
```

`version` protects individual records:

```text
Is this incoming state newer or older than what I already know?
```

Using both allows the agent to avoid duplicate work while also protecting against stale or out-of-order updates.

### Why hash the snapshot?

A full record-by-record comparison is unnecessary when the snapshot itself has not changed.

The stored SHA-256 hash provides a cheap early exit.

### Why manual review instead of last-write-wins?

Automatically applying the latest observed change would be simple, but it could destroy a legitimate local modification.

When both the local state and warehouse state changed independently, this implementation prefers data safety over silently guessing which source is correct.

---

## Current assumptions

For the scope of this implementation:

* Event IDs are monotonically increasing.
* Record versions increase when warehouse records change.
* Input JSON is assumed to be structurally valid.
* The feed is represented with local JSON files rather than an external API.
* Conflicts are persisted but not resolved through an interactive workflow.
* One reconciliation process is assumed to run at a time.

These assumptions keep the implementation focused on reconciliation behaviour rather than infrastructure.

---

## What I would do next

With more time I would extend the system in several directions.

### Atomic event processing

The record update, decision log entry, conflict creation, and checkpoint update should be committed in a single database transaction.

This would ensure that a process crash cannot update a record without updating its checkpoint, or vice versa.

### Stronger feed guarantees

I would add validation for:

* duplicate event IDs;
* event gaps;
* malformed payloads;
* invalid version numbers;
* unsupported operations.

### Conflict resolution workflow

Conflicts currently stop at `manual_review`.

A production version could support explicit decisions such as:

```text
ACCEPT_FEED
KEEP_LOCAL
MERGE
```

and then clear the local dirty flag when appropriate.

### Snapshot deletions

The current implementation handles explicit incremental delete events.

A production snapshot reconciler could additionally detect records that disappeared from a full authoritative snapshot and decide whether absence represents deletion.

### Concurrency

For multiple reconciliation workers I would introduce stronger transaction boundaries and locking or move the state store to a database such as PostgreSQL.

### Observability

I would expose metrics such as:

```text
events_processed
records_updated
operations_skipped
conflicts_detected
reconciliation_duration
```

along with structured application logs.

### Real warehouse integration

The JSON feed adapters could be replaced with an API, message queue, or warehouse client while keeping the reconciliation logic largely unchanged.

---

## AI tooling

AI tools were used during development as an engineering assistant.

All implementation choices, reconciliation rules, trade-offs, and failure cases in this repository were reviewed and are intended to be explainable and defensible by the author.
