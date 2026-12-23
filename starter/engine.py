"""Legacy scheduler: all dependencies must complete successfully."""

from graph import decode, parse


class Scheduler:
    def __init__(self, spec):
        self.graph = parse(spec)
        self._state = dict.fromkeys(self.graph.order, "waiting")
        self._launches = []
        self._seen = {}
        self._advance()

    def _advance(self):
        for node in self.graph.order:
            if self._state[node] != "waiting":
                continue
            values = [self._state[p] for p in self.graph.parents[node]]
            if "waiting" in values or "running" in values:
                continue
            if "failed" in values:
                self._state[node] = "failed"
            elif "cancelled" in values:
                self._state[node] = "cancelled"
            else:
                self._state[node] = "running"
                self._launches.append(node)

    def apply(self, event):
        eid, payload = decode(self.graph, event)
        if eid in self._seen:
            if self._seen[eid] != payload:
                raise ValueError("event id conflict")
            return
        node, result, _chosen = payload
        if self._state[node] == "waiting":
            raise ValueError("not running yet")
        self._seen[eid] = payload
        if self._state[node] == "running":
            self._state[node] = result
            self._advance()

    def snapshot(self):
        return {"state": self._state.copy(), "launches": self._launches.copy()}

    def trace(self):
        """Implement per-edge verdicts and effective predecessors."""
        raise NotImplementedError("trace not implemented")
