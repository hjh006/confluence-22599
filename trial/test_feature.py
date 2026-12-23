"""Executable examples and exhaustive two-input join tables for the public API."""

import itertools
import random
import unittest

from engine import Scheduler
from run import replay


def finish(node, result="ok", pick=(), eid=None):
    return {"id": eid or node, "node": node, "result": result, "pick": list(pick)}


class Routes(unittest.TestCase):
    def check(self, flow, states, launches, edges, effective):
        self.assertEqual(flow.snapshot(), {"state": states, "launches": launches})
        self.assertEqual(flow.trace(), {"edges": edges, "effective": effective})

    def test_nested_many_one_shared_guard_and_unconditional(self):
        spec = {
            "nodes": {"Z": {"route": "many"}, "D": {"route": "one"},
                      "A": {}, "B": {}, "C": {}, "F": {}, "H": {}, "J": {}},
            "edges": [["Z", "D", "x"], ["Z", "C", "x"], ["Z", "B", "y"],
                      ["Z", "A", None], ["D", "F", "u"], ["D", "H", "v"],
                      ["F", "J", None], ["H", "J", None]],
        }
        flow = Scheduler(spec)
        states = dict.fromkeys(spec["nodes"], "waiting")
        states["Z"] = "running"
        edges = {f"{s}>{t}": "pending" for s, t, _ in spec["edges"]}
        active = {n: [] for n in "ABCDFHJ"}
        self.check(flow, states, ["Z"], edges, active)

        spec["edges"][0][2] = "changed"
        spec["nodes"]["D"]["route"] = "many"
        event = finish("Z", pick=["y", "x"])
        self.assertIsNone(flow.apply(event))
        event["pick"].clear()
        states["Z"] = "ok"
        for name in "ABCD":
            states[name] = "running"
            edges["Z>" + name] = "on"
            active[name] = ["Z"]
        launched = list("ZABCD")
        self.check(flow, states, launched, edges, active)
        flow.apply(finish("Z", pick=["x", "y"]))
        self.check(flow, states, launched, edges, active)
        for bad in [finish("Z", pick=["x"]), finish("Z", pick=["x", "y", "x"]),
                    finish("D", pick=["v", "u"]), finish("F"), finish("D", pick=["w"]),
                    finish("D", "cancelled", ["u"]), finish("D", "failed", ["v"])]:
            with self.assertRaises(ValueError):
                flow.apply(bad)
            self.check(flow, states, launched, edges, active)

        flow.apply(finish("D", pick=["u"]))
        states.update(D="ok", F="running", H="skipped")
        edges.update({"D>F": "on", "D>H": "off", "H>J": "off"})
        active["F"] = ["D"]
        launched.append("F")
        self.check(flow, states, launched, edges, active)
        flow.apply(finish("F"))
        states.update(F="ok", J="running")
        edges["F>J"] = "on"
        active["J"] = ["F"]
        launched.append("J")
        self.check(flow, states, launched, edges, active)

    def test_empty_pick_unconditional_and_late_ids(self):
        graph = {"nodes": {"R": {"route": "one"}, "T": {}, "U": {}, "S": {}},
                 "edges": [["R", "T", "x"], ["R", "U", None], ["T", "S", None]]}
        rows = replay({"graph": graph, "events": [
            {"id": "R", "node": "R", "result": "ok"},
            finish("R"), finish("T", "cancelled"), finish("T", "cancelled"),
            finish("T", "failed"), finish("R", pick=["x"], eid="late"),
            finish("R", "failed", eid="late"), finish("R", pick=["unknown"], eid="bad"),
            finish("U", eid="bad"),
        ]})
        self.assertEqual(rows[0], {
            "state": dict(R="running", S="waiting", T="waiting", U="waiting"),
            "launches": ["R"], "error": None, "effective": {"T": [], "U": [], "S": []},
            "edges": dict.fromkeys(["R>T", "R>U", "T>S"], "pending")})
        for i, row in enumerate(rows[1:], 1):
            self.assertEqual(row, {
                "state": dict(R="ok", S="skipped", T="skipped",
                              U="ok" if i == 9 else "running"),
                "launches": ["R", "U"], "error": "ValueError" if i in (5, 7, 8) else None,
                "effective": {"T": [], "S": [], "U": ["R"]},
                "edges": {"R>T": "off", "R>U": "on", "T>S": "off"}})

    def test_mutable_observations_and_early_completion(self):
        graph = {"nodes": {"z": {}, "a": {}, "t": {"join": "any"}, "u": {}},
                 "edges": [["z", "t", None], ["a", "t", None], ["t", "u", None]]}
        flow = Scheduler(graph)
        flow.apply(finish("z"))
        saved = flow.trace()
        flow.apply(finish("t"))
        flow.snapshot()["state"].clear()
        flow.snapshot()["launches"].clear()
        flow.trace()["edges"].clear()
        flow.trace()["effective"]["t"].append("fake")
        flow.apply(finish("a", "failed"))
        self.assertEqual(saved["effective"]["t"], ["z"])
        self.assertEqual(saved["edges"]["t>u"], "pending")
        self.check(flow, dict(z="ok", a="failed", t="ok", u="running"), list("aztu"),
                   {"z>t": "on", "a>t": "failed", "t>u": "on"},
                   {"t": ["a", "z"], "u": ["t"]})

    def test_join_matrix_every_prefix(self):
        # Table columns are all, any, settled. Compare both arrival orders
        # against tabulated outcomes, without calling any scheduler internals.
        table = {
            "00": "sss", "01": "rrr", "0c": "ccr", "0f": "ffr",
            "11": "rrr", "1c": "crr", "1f": "frr",
            "cc": "ccr", "cf": "ffr", "ff": "ffr",
        }
        names = dict(s="skipped", r="running", c="cancelled", f="failed", w="waiting")
        verdict = {"0": "off", "1": "on", "c": "cancelled", "f": "failed"}
        rng = random.Random(37219)
        for x, y, order in itertools.product(verdict, verdict, ("UV", "VU")):
            with self.subTest(x=x, y=y, order=order):
                edges = [[s, t, "go"] for s in "UV" for t in "ABC"]
                rng.shuffle(edges)
                flow = Scheduler({"nodes": {"U": {"route": "one"}, "V": {"route": "many"},
                                            "A": {}, "B": {"join": "any"},
                                            "C": {"join": "settled"}}, "edges": edges})
                state = dict(U="running", V="running", A="waiting", B="waiting", C="waiting")
                launches = ["U", "V"]
                trace = {s + ">" + t: "pending" for s, t, _ in edges}
                active = []
                self.check(flow, state, launches, trace, {t: [] for t in "ABC"})
                steps = ["wrw" if x == "1" else "www", table["".join(sorted([x, y]))]]
                for s, code, expected in zip(order, (x, y), steps):
                    state[s] = "ok" if code in "01" else names[code]
                    flow.apply(finish(s, state[s], ["go"] if code == "1" else []))
                    if code != "0":
                        active.append(s)
                    for t, outcome in zip("ABC", expected):
                        trace[s + ">" + t] = verdict[code]
                        state[t] = names[outcome]
                        if outcome == "r" and t not in launches:
                            launches.append(t)
                    self.check(flow, state, launches, trace, {t: sorted(active) for t in "ABC"})

    def test_any_with_failure_and_pending_then_settled_cleanup(self):
        graph = {
            "nodes": {"P": {}, "Q": {}, "R": {}, "X": {"join": "any"},
                      "Y": {"route": "one"}, "Z": {"join": "settled"},
                      "A": {"join": "settled"}},
            "edges": [[s, t, None] for s in "PQR" for t in "XYZ"] + [["Y", "A", "go"]],
        }
        flow = Scheduler(graph)
        states = dict.fromkeys("PQR", "running") | dict.fromkeys("XYZA", "waiting")
        launches = list("PQR")
        edges = {f"{s}>{t}": "pending" for s, t, _ in graph["edges"]}
        effective = {t: [] for t in "XYZA"}
        self.check(flow, states, launches, edges, effective)
        for source, result in [("Q", "failed"), ("P", "ok"), ("R", "cancelled")]:
            flow.apply(finish(source, result))
            states[source] = result
            for target in "XYZ":
                edges[source + ">" + target] = "on" if result == "ok" else result
                effective[target] = sorted(effective[target] + [source])
            if source == "P":
                states["X"] = "running"
                launches.append("X")
            if source == "R":
                states.update(Y="failed", A="running", Z="running")
                launches.extend(["A", "Z"])  # A enters the Kahn heap before Z is popped.
                effective["A"] = ["Y"]
                edges["Y>A"] = "failed"
            self.check(flow, states, launches, edges, effective)
        flow.apply(finish("Y", "ok", ["go"]))
        self.check(flow, states, launches, edges, effective)
        with self.assertRaises(ValueError):
            flow.apply(finish("Y", "failed"))
        self.check(flow, states, launches, edges, effective)

    def test_deep_skip_and_fault_propagation(self):
        chain = [f"N{i}" for i in range(2401)]
        nodes = {n: {"route": "one"} for n in chain}
        edges = [[s, t, "x"] for s, t in zip(chain, chain[1:])]
        for result, child, mark in [("ok", "skipped", "off"), ("failed", "failed", "failed"),
                                    ("cancelled", "cancelled", "cancelled")]:
            with self.subTest(result=result):
                flow = Scheduler({"nodes": nodes, "edges": edges})
                flow.apply(finish(chain[0], result))
                self.check(flow, {chain[0]: result, **dict.fromkeys(chain[1:], child)},
                           [chain[0]], {f"{s}>{t}": mark for s, t, _ in edges},
                           {t: [] if mark == "off" else [s] for s, t, _ in edges})


if __name__ == "__main__":
    unittest.main()
