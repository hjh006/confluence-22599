"""Run from the candidate workspace. Only public API, no oracle imports."""

import json

from engine import Scheduler


def check():
    checks = []
    spec = {"nodes": {"A": {"route": "one"}, "B": {}, "C": {}},
            "edges": [["A", "B", "x"], ["A", "C", "y"]]}
    original = json.dumps(spec, sort_keys=True)
    scheduler = Scheduler(spec)
    checks.append(original == json.dumps(spec, sort_keys=True))
    spec["nodes"].clear()
    spec["edges"][0][2] = "y"
    event = {"id": "one", "node": "A", "result": "ok", "pick": ["x"]}
    pristine = json.dumps(event, sort_keys=True)
    checks.append(scheduler.apply(event) is None)
    checks.append(pristine == json.dumps(event, sort_keys=True))
    event["pick"].clear()
    scheduler.apply(json.loads(pristine))
    expected = {"state": {"A": "ok", "B": "running", "C": "skipped"}, "launches": ["A", "B"]}
    branch = {"edges": {"A>B": "on", "A>C": "off"}, "effective": {"B": ["A"], "C": []}}
    record = scheduler.snapshot()
    trace = scheduler.trace()
    record["state"].clear()
    record["launches"].append("C")
    trace["effective"]["B"].clear()
    trace["edges"].clear()
    checks.append(scheduler.snapshot() == expected and scheduler.trace() == branch)
    for graph in (
        {"nodes": {"U": {}}, "edges": [["U", "U", None]]},
        {"nodes": {"U": {}, "V": {}}, "edges": [["U", "V", "x"]]},
        {"nodes": {"U": {}, "V": {}}, "edges": [["U", "V", None], ["U", "V", None]]},
        {"nodes": {"U": {"route": "bad"}}, "edges": []},
        {"nodes": {"U": {}}, "edges": [["U", "V", None]]},
    ):
        try:
            Scheduler(graph)
        except ValueError:
            checks.append(True)
        else:
            checks.append(False)
    return checks


if __name__ == "__main__":
    print(json.dumps(check()))
