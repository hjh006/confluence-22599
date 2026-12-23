"""Immutable topology, validation and local wire format shared by all candidates."""

import heapq
import re
from dataclasses import dataclass
from types import MappingProxyType

SYMBOL = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
JOINS = ("all", "any", "settled")
ROUTES = ("plain", "one", "many")
RESULTS = ("ok", "failed", "cancelled")


def symbol(value):
    if not isinstance(value, str) or not SYMBOL.fullmatch(value):
        raise ValueError("invalid symbol")
    return value


@dataclass(frozen=True)
class Config:
    join: str
    route: str
    labels: frozenset[str]


@dataclass(frozen=True)
class Graph:
    order: tuple[str, ...]
    nodes: object
    parents: object
    children: object


def parse(spec):
    """Check a simple DAG and return a stable Kahn ordering; no recursion."""
    if not isinstance(spec, dict) or set(spec) != {"nodes", "edges"}:
        raise ValueError("spec needs nodes and edges")
    nodes, edges = spec["nodes"], spec["edges"]
    if not isinstance(nodes, dict) or not nodes or not isinstance(edges, list):
        raise ValueError("need nonempty nodes and an edge list")
    for name, cfg in nodes.items():
        symbol(name)
        if (not isinstance(cfg, dict) or set(cfg) - {"join", "route"}
                or cfg.get("join", "all") not in JOINS
                or cfg.get("route", "plain") not in ROUTES):
            raise ValueError("unknown node option")
    inc = {n: {} for n in nodes}
    out = {n: {} for n in nodes}
    for edge in edges:
        if not isinstance(edge, list) or len(edge) != 3:
            raise ValueError("expected [source, target, guard]")
        source, target, guard = edge
        if symbol(source) not in nodes or symbol(target) not in nodes:
            raise ValueError("unknown endpoint")
        if source in inc[target]:
            raise ValueError("duplicate edge")
        if guard is not None:
            symbol(guard)
            if nodes[source].get("route", "plain") == "plain":
                raise ValueError("guard on plain node")
        inc[target][source] = out[source][target] = guard
    degree = {n: len(inc[n]) for n in nodes}
    queue = [n for n, d in degree.items() if d == 0]
    heapq.heapify(queue)
    order = []
    while queue:
        n = heapq.heappop(queue)
        order.append(n)
        for child in out[n]:
            degree[child] -= 1
            if degree[child] == 0:
                heapq.heappush(queue, child)
    if len(order) != len(nodes):
        raise ValueError("cycle")
    configs = {
        n: Config(c.get("join", "all"), c.get("route", "plain"),
                  frozenset(g for g in out[n].values() if g is not None))
        for n, c in nodes.items()
    }

    def freeze(table):
        return MappingProxyType({k: MappingProxyType(dict(sorted(v.items())))
                                 for k, v in table.items()})

    return Graph(tuple(order), MappingProxyType(configs), freeze(inc), freeze(out))


def decode(graph, event):
    """Normalize a validated delivery, independent of the engine's current state."""
    if (not isinstance(event, dict)
            or not {"id", "node", "result"} <= set(event)
            or set(event) - {"id", "node", "result", "pick"}):
        raise ValueError("invalid event keys")
    eid, node = symbol(event["id"]), symbol(event["node"])
    result, pick = event["result"], event.get("pick", [])
    if node not in graph.nodes or result not in RESULTS or not isinstance(pick, list):
        raise ValueError("invalid completion")
    chosen = frozenset(map(symbol, pick))
    cfg = graph.nodes[node]
    if (len(chosen) != len(pick) or not chosen <= cfg.labels
            or (result != "ok" and chosen)
            or (cfg.route == "one" and len(chosen) > 1)):
        raise ValueError("invalid selection")
    return eid, (node, result, chosen)
