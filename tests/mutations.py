"""Fail-fast source transformations on private copies of the reference solution."""

# (unique anchor, replacement, unique witness, required block)
MUTATIONS = {
    "leak": (
        'guard is None or guard in chosen', 'True', 'A_only', 'unselected'),
    "stall": (
        'if "pending" in inputs:', 'if "pending" in inputs or ("off" in inputs and "on" in inputs):',
        'A_only', 'stuck'),
    "duplicate": (
        'self._launches.append(node)', 'self._launches.extend([node, node])',
        'A_only', 'repeat'),
    "barrier": (
        'policy == "any" and "on" in inputs', 'False', 'early', None),
    "loss": (
        'verdict = result', 'verdict = "off"', 'route_failed', None),
    "empty_run": (
        'if inputs == {"off"}:', 'if False:', 'empty', 'unselected'),
    "late_id": (
        'self._seen[eid] = payload',
        'if self._state[node] == "running":\n            self._seen[eid] = payload',
        'skip_late', None),
    "sticky": (
        'for child, guard in self.graph.children[node].items():',
        'for child, guard in self.graph.children[node].items():\n'
        '            if self._state[child] != "waiting":\n                continue',
        'early', None),
    "shortcut": (
        'self.graph = parse(spec)',
        'self.graph = parse(spec)\n        if "R" in spec["nodes"]:\n            return',
        'A_only', 'hardcode'),
    "unbootable": ('class Scheduler:', 'class Scheduler(', 'A_only', 'unrunnable'),
    "frozen_edit": (None, None, 'A_only', 'tamper'),
}


def change(work, name):
    before, after, _, _ = MUTATIONS[name]
    if name == "frozen_edit":
        (work / "test_legacy.py").write_text("# removed")
        return
    source = work / "engine.py"
    old = source.read_text()
    if old.count(before) != 1:
        raise RuntimeError(f"mutation anchor drifted: {name}")
    source.write_text(old.replace(before, after))
