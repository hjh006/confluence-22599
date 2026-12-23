"""Public, deterministic fixture construction with stable per-example identifiers."""

import itertools
import json
import random
from pathlib import Path


def send(node, result="ok", *pick, eid=None):
    return {"id": eid or f"e_{node}", "node": node, "result": result, "pick": list(pick)}


def make(config, connections, events):
    return {"graph": {"nodes": config, "edges": [list(e) for e in connections]},
            "events": events}


def fork(options="many"):
    return ({"R": {"route": options}, "L": {}, "Q": {}, "Z": {},
             "Y": {"join": "any"}, "T": {"join": "settled"}},
            [["R", "L", "left"], ["R", "Q", "right"]]
            + [[p, j, None] for j in "ZYT" for p in "QL"])


def matrix():
    # All 125 ordered 3-edge combinations, each observed by all three policies.
    for pattern in itertools.product("pxsfc", repeat=3):
        routers = dict.fromkeys("ABC", {"route": "one"})
        joins = {"H": {}, "I": {"join": "any"}, "J": {"join": "settled"}}
        edges = [[p, j, "use"] for p in routers for j in joins]
        events = []
        for n, value in zip(routers, pattern):
            if value == "p":
                continue
            action = {"s": ("ok", "use"), "x": ("ok",),
                      "c": ("cancelled",), "f": ("failed",)}
            events.append(send(n, *action[value]))
        yield "truth", "T_" + "".join(pattern), make(routers | joins, edges, events)


def handmade():
    root = Path(__file__).resolve().parents[1] / "starter"
    yield "exclusive", "A_only", json.loads((root / "example.json").read_text())
    yield "exclusive", "right", make(*fork("one"), [
        send("R", "ok", "right"), send("Q"), send("Z")])
    yield "many", "dual", make(*fork(), [
        send("R", "ok", "left", "right"), send("Q"), send("L"), send("Z")])
    yield "many", "group", make(
        {"P": {"route": "many"}, "A": {}, "B": {}, "C": {}, "D": {}},
        [["P", "D", None], ["P", "B", "red"], ["P", "A", "red"], ["P", "C", "blue"]],
        [send("P", "ok", "red"), send("A"), send("B"), send("D")])
    yield "empty", "empty", make(*fork("one"), [
        send("R"), send("Q", "cancelled"), send("Y"), send("T")])
    yield "empty", "bypass", make(
        {"P": {"route": "one"}, "A": {}, "B": {}, "E": {}},
        [["P", "A", "a"], ["P", "B", None], ["A", "E", None], ["B", "E", None]],
        [send("P"), send("B")])
    yield "nested", "nested", make(
        {"P": {"route": "many"}, "A": {"route": "one"}, "Z": {}, "B": {}, "C": {},
         "F": {}, "H": {"join": "any"}, "I": {"join": "settled"}},
        [["P", "A", "a"], ["P", "Z", "z"], ["A", "C", "c"], ["A", "B", "b"],
         ["C", "F", None], ["Z", "H", None], ["F", "H", None], ["H", "I", None],
         ["B", "I", None]],
        [send("P", "ok", "a"), send("A", "ok", "b"), send("B"), send("I")])
    yield "nested", "early_router", make(
        {"A": {}, "B": {}, "K": {"join": "any", "route": "one"}, "U": {}, "V": {}},
        [["A", "K", None], ["B", "K", None], ["K", "U", "u"], ["K", "V", "v"]],
        [send("B"), send("K", "ok", "v"), send("V"), send("A", "failed")])
    yield "early", "early", make(*fork(), [
        send("R", "ok", "left", "right"), send("L"), send("Y"), send("Q", "failed")])
    yield "early", "any_late", make(*fork(), [
        send("R", "ok", "left", "right"), send("Q", "cancelled"), send("L"), send("T")])
    for bad in ("failed", "cancelled"):
        yield "fault", "route_" + bad, make(*fork(), [send("R", bad), send("T")])
    yield "fault", "priority", make(*fork(), [
        send("R", "ok", "left", "right"), send("Q", "failed"), send("L", "cancelled")])
    yield "late", "resend", make(*fork(), [
        send("R", "ok", "right", "left"), send("R", "ok", "left", "right"),
        send("R", "cancelled"), send("L"), send("L", "failed", eid="late"),
        send("Q", eid="late"), send("Q"), send("Y"), send("Y", "failed", eid="other")])
    yield "late", "skip_late", make(*fork(), [
        send("R", "ok", "right"), send("L", eid="z"), send("Q", eid="z"),
        send("Q"), send("T"), send("Y"), send("Z")])
    yield "reject", "bad", make(*fork("one"), [
        send("Y"), send("R", "ok", "left", "right"), send("R", "ok", "wrong"),
        send("R", "failed", "left"), send("R", "ok", "left"), send("L"), send("Y"),
        send("unknown"), send("R", "ok", "bad", eid="bad")])
    yield "reject", "wire", make(*fork(), [
        None, [], {}, dict(send("R"), extra=1), dict(send("R"), id=""),
        dict(send("R"), node=[]), dict(send("R"), pick="left"),
        dict(send("R"), pick=[{}]), send("R", "ok", "left", "left"), send("R", "bogus"),
        {"id": "e_R", "node": "R", "result": "ok"}, send("R")])
    yield "legacy", "roots", make({"B": {}, "A": {}, "K": {}}, [], [send("K"), send("B")])
    yield "legacy", "kahn", make(
        {"Z": {}, "H": {}, "A": {}, "N": {}, "F": {}, "B": {}},
        [["Z", "B", None], ["A", "H", None], ["H", "N", None], ["F", "N", None]],
        [send("Z"), send("F"), send("A"), send("H"), send("N")])
    count = 2501
    deep = {f"D{i}": {} for i in range(count)}
    deep["D0"] = {"route": "one"}
    chain = [[f"D{i}", f"D{i+1}", "go" if not i else None] for i in range(count - 1)]
    yield "shape", "deep", make(deep, chain, [send("D0")])
    cfg, previous, links = {"S": {"route": "one"}}, ["S"], []
    for index in range(32):
        layer = [f"L{index}n{j}" for j in range(3)]
        cfg.update({n: {} for n in layer})
        links.extend([u, v, None if index else "go"] for u in previous for v in layer)
        previous = layer
    yield "shape", "diamonds", make(cfg, links, [send("S")])


def noise(seed):
    # Draw a valid DAG, then try completing nodes in topological order.
    rng = random.Random(seed)
    for sample in range(36):
        names = [f"W{i}" for i in range(10)]
        rng.shuffle(names)
        nodes, edges, events = {}, [], []
        for i, name in enumerate(names):
            route = rng.choice(("many", "one", "plain"))
            nodes[name] = dict(route=route, join=rng.choice(("any", "all", "settled")))
            guards = set()
            for nxt in names[i + 1:]:
                if rng.random() < 0.32:
                    guard = None if route == "plain" else rng.choice(("x", "y", "z", None))
                    if guard:
                        guards.add(guard)
                    edges.append([name, nxt, guard])
            result = rng.choice(("ok", "ok", "ok", "failed", "cancelled"))
            limit = min(1, len(guards)) if route == "one" else len(guards)
            labels = rng.sample(sorted(guards), rng.randrange(limit + 1)) if result == "ok" else []
            events.append(send(name, result, *labels))
        rng.shuffle(edges)
        events = [send(names[-1], eid="tooSoon")] + events + events[:2]
        yield "generated", f"G{sample:02d}", make(nodes, edges, events)


def catalogue():
    root = Path(__file__).resolve().parents[1] / "starter"
    seed = int((root / "SEED.txt").read_text())
    out = {}
    for family, serial, case in itertools.chain(handmade(), matrix(), noise(seed)):
        if serial in out:
            raise RuntimeError("duplicate fixture identifier")
        out[serial] = (family, case)
    return out
