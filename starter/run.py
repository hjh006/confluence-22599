"""Replay one whole scenario on stdin and emit its fully observable prefixes."""

import json
import sys

from engine import Scheduler


def replay(case):
    scheduler = Scheduler(case["graph"])
    rows = []

    def record(error=None):
        rows.append({"error": error, **scheduler.snapshot(), **scheduler.trace()})

    record()
    for event in case["events"]:
        try:
            scheduler.apply(event)
        except ValueError:
            record("ValueError")
        else:
            record()
    return rows


if __name__ == "__main__":
    json.dump(replay(json.load(sys.stdin)), sys.stdout, sort_keys=True, indent=2)
    print()
