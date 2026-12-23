"""Specification by reconstruction. No candidate imports or retained edge states."""

import re
from bisect import insort

# Indexed by 4*has_success + 2*has_failure + has_cancellation, after off is erased.
# Each row gives (all, any, settled) when all predecessor decisions are known.
CLOSED = (
    ("skipped",   "skipped",   "skipped"),
    ("cancelled", "cancelled", "running"),
    ("failed",    "failed",    "running"),
    ("failed",    "failed",    "running"),
    ("running",   "running",   "running"),
    ("cancelled", "running",   "running"),
    ("failed",    "running",   "running"),
    ("failed",    "running",   "running"),
)
COLUMN = {"all": 0, "any": 1, "settled": 2}
PROPAGATE = {
    "waiting": "pending", "running": "pending", "skipped": "off",
    "failed": "failed", "cancelled": "cancelled",
}


def order(nodes, parents, downstream):
    remaining = {name: len(parents[name]) for name in nodes}
    ready = sorted(n for n in nodes if not remaining[n])
    result = []
    while ready:
        source = ready.pop(0)
        result.append(source)
        for target in downstream[source]:
            remaining[target] -= 1
            if not remaining[target]:
                insort(ready, target)
    if len(result) != len(nodes):
        raise ValueError("oracle only accepts validated acyclic fixtures")
    return result


def canonical(message, configs, available):
    def name(value):
        return type(value) is str and re.fullmatch("[a-zA-Z][a-zA-Z_0-9]{0,31}", value)

    if type(message) is not dict:
        return None
    if set(message) - {"pick"} != {"node", "id", "result"}:
        return None
    key, n, value = (message[k] for k in ("id", "node", "result"))
    if not name(key) or not name(n) or n not in configs:
        return None
    labels = message.get("pick", [])
    if value not in ["failed", "ok", "cancelled"] or type(labels) is not list:
        return None
    limit = {"plain": 0, "one": 1, "many": len(available[n])}
    count = limit[configs[n].get("route", "plain")] if value == "ok" else 0
    if len(labels) > count or not all(name(x) and x in available[n] for x in labels):
        return None
    if len(set(labels)) != len(labels):
        return None
    return key, (n, value, tuple(sorted(labels)))


def expected(case):
    graph = case["graph"]
    cfg = graph["nodes"]
    parents = {n: [] for n in cfg}
    downstream = {n: [] for n in cfg}
    available = {n: set() for n in cfg}
    for u, v, guard in graph["edges"]:
        parents[v].append((u, guard))
        downstream[u].append(v)
        if guard is not None:
            available[u].add(guard)
    topo = order(cfg, parents, downstream)
    completions, ids, starts, started = {}, {}, [], set()

    def reconstruct(error):
        state, edges, effective = {}, {}, {}
        for n in topo:
            incoming = {}
            for p, guard in parents[n]:
                label = PROPAGATE.get(state[p])
                if label is None:
                    active = guard is None or guard in completions[p][1]
                    label = ("off", "on")[active]
                incoming[p] = edges[f"{p}>{n}"] = label
            if incoming:
                effective[n] = sorted(p for p, x in incoming.items()
                                      if x in ("on", "failed", "cancelled"))
            if n in completions:
                state[n] = completions[n][0]
                continue
            choice = COLUMN[cfg[n].get("join", "all")]
            categories = incoming.values()
            if not incoming:
                decision = "running"
            elif "pending" in categories:
                decision = "running" if (choice == 1 and "on" in categories) else "waiting"
            else:
                index = sum(w for x, w in (("on", 4), ("failed", 2), ("cancelled", 1))
                            if x in categories)
                decision = CLOSED[index][choice]
            state[n] = decision
            if decision == "running" and n not in started:
                starts.append(n)
                started.add(n)
        return dict(error=error, state=state, launches=list(starts),
                    edges=edges, effective=effective)

    rows = [reconstruct(None)]
    for event in case["events"]:
        error = "ValueError"
        record = canonical(event, cfg, available)
        if record:
            eid, payload = record
            node, value, labels = payload
            last = rows[-1]["state"][node]
            if eid in ids:
                if ids[eid] == payload:
                    error = None
            elif last != "waiting":
                error = None
                ids[eid] = payload
                if last == "running":
                    completions[node] = (value, labels)
        rows.append(reconstruct(error))
    return rows
