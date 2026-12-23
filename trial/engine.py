"""Conditional DAG scheduler with deterministic, one-way state transitions."""

from graph import decode, parse


def _join(policy, verdicts):
    """Resolve a non-root once. An inactive input is distinct from an undecided one."""
    if policy == "any" and "on" in verdicts:
        return "running"
    if "pending" in verdicts:
        return "waiting"
    if not verdicts - {"off"}:
        return "skipped"
    if policy == "settled":
        return "running"
    if "failed" in verdicts:
        return "failed"
    if "cancelled" in verdicts:
        return "cancelled"
    return "running"


class Scheduler:
    def __init__(self, spec):
        self.graph = parse(spec)
        self._state = dict.fromkeys(self.graph.order, "waiting")
        self._launches = []
        self._seen = {}
        self._chosen = {}
        self._advance()

    def _verdict(self, source, guard):
        """Use the actual completion of the source, never a later delivery."""
        state = self._state[source]
        if state in ("waiting", "running"):
            return "pending"
        if state == "skipped":
            return "off"
        if state == "ok":
            return "on" if guard is None or guard in self._chosen[source] else "off"
        return state  # Faults propagate even on guarded edges.

    def _advance(self):
        # All changes travel forward. Each parent has reached its final state
        # for this round before its children are visited, even across deep skips.
        for node in self.graph.order:
            if self._state[node] != "waiting":
                continue
            parents = self.graph.parents[node]
            if parents:
                inputs = {self._verdict(p, g) for p, g in parents.items()}
                result = _join(self.graph.nodes[node].join, inputs)
            else:
                result = "running"
            self._state[node] = result
            if result == "running":
                self._launches.append(node)

    def apply(self, event):
        eid, payload = decode(self.graph, event)
        if eid in self._seen:
            if self._seen[eid] != payload:
                raise ValueError("event id conflict")
            return
        node, result, chosen = payload
        if self._state[node] == "waiting":
            raise ValueError("not running yet")
        # All checks precede the first write. Late IDs are retained for
        # conflict detection but must never change the actual route.
        self._seen[eid] = payload
        if self._state[node] == "running":
            self._state[node] = result
            if result == "ok":
                self._chosen[node] = chosen
            self._advance()

    def snapshot(self):
        return {"state": self._state.copy(), "launches": self._launches.copy()}

    def trace(self):
        """Take a fresh observation, including parents resolved after early joins."""
        edges = {}
        effective = {}
        for node, parents in self.graph.parents.items():
            if not parents:
                continue
            active = effective[node] = []
            # parse() freezes each parent map in ascending name order.
            for source, guard in parents.items():
                verdict = self._verdict(source, guard)
                edges[f"{source}>{node}"] = verdict
                if verdict not in ("pending", "off"):
                    active.append(source)
        return {"edges": edges, "effective": effective}
