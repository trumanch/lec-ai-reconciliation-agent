import json
from pathlib import Path


EVENTS_PATH = Path("data/events.json")
SNAPSHOT_PATH = Path("data/snapshot.json")


def load_events():
    with open(EVENTS_PATH, "r", encoding="utf-8") as file:
        return json.load(file)


def load_snapshot():
    with open(SNAPSHOT_PATH, "r", encoding="utf-8") as file:
        return json.load(file)


def get_events_after(last_event_id):
    events = load_events()

    return [
        event
        for event in events
        if event["event_id"] > last_event_id
    ]