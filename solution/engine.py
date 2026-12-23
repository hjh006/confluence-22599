"""A single-writer, level-propagating scheduler for guarded DAGs."""

from graph import decode, parse


class Scheduler:
    def __init__(self, spec):
        self.graph = parse(spec)
        self._state = dict.fromkeys(self.graph.order, "waiting")
        self._launches = []
        self._seen = {}
        self._edges = {
            (source, dest): "pending"
            for source in self.graph.order
            for dest in self.graph.children[source]
        }
        self._advance()

    def _finish(self, node, result, chosen=()):
        """An edge is resolved once, even if its destination has already run."""
        self._state[node] = result
        for child, guard in self.graph.children[node].items():
            if result == "ok":
                verdict = "on" if guard is None or guard in chosen else "off"
            elif result == "skipped":
                verdict = "off"
            else:
                verdict = result
            self._edges[node, child] = verdict

    def _decision(self, node):
        parents = self.graph.parents[node]
        if not parents:
            return "running"
        inputs = {self._edges[p, node] for p in parents}
        policy = self.graph.nodes[node].join
        if policy == "any" and "on" in inputs:
            return "running"
        if "pending" in inputs:
            return "waiting"
        if inputs == {"off"}:
            return "skipped"
        if policy == "settled":
            return "running"
        if "failed" in inputs:
            return "failed"
        if "cancelled" in inputs:
            return "cancelled"
        return "running"

    def _advance(self):
        # Each parent is visited before its children. A new terminal verdict
        # therefore cannot invalidate an earlier decision within this sweep.
        for node in self.graph.order:
            if self._state[node] != "waiting":
                continue
            decision = self._decision(node)
            if decision == "running":
                self._state[node] = decision
                self._launches.append(node)
            elif decision != "waiting":
                self._finish(node, decision)

    def apply(self, event):
        eid, payload = decode(self.graph, event)
        if eid in self._seen:
            if self._seen[eid] != payload:
                raise ValueError("event id conflict")
            return
        node, result, chosen = payload
        if self._state[node] == "waiting":
            raise ValueError("not running yet")
        self._seen[eid] = payload
        if self._state[node] == "running":
            self._finish(node, result, chosen)
            self._advance()

    def snapshot(self):
        return {"state": self._state.copy(), "launches": self._launches.copy()}

    def trace(self):
        # parse() sorted the immutable parent lists lexicographically.
        return {
            "edges": {f"{u}>{v}": state for (u, v), state in self._edges.items()},
            "effective": {
                n: [p for p in parents if self._edges[p, n] not in ("off", "pending")]
                for n, parents in self.graph.parents.items() if parents
            },
        }
