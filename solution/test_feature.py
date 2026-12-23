"""Public-API tests for conditional dispatch; all fixtures are synthetic."""

import unittest

from engine import Scheduler


def result(flow, eid, node, outcome="ok", *labels):
    flow.apply({"id": eid, "node": node, "result": outcome, "pick": list(labels)})


def fork(route="one", policy="all"):
    return Scheduler({
        "nodes": {"R": {"route": route}, "B": {}, "A": {}, "C": {},
                  "J": {"join": policy}},
        "edges": [["R", "B", "y"], ["R", "A", "x"], ["B", "C", None],
                  ["C", "J", None], ["A", "J", None]],
    })


class Branching(unittest.TestCase):
    def test_chain_skip(self):
        flow = fork()
        result(flow, "seen", "R", "ok", "x")
        self.assertEqual(flow.snapshot()["state"],
                         {"R": "ok", "A": "running", "B": "skipped",
                          "C": "skipped", "J": "waiting"})
        result(flow, "ack", "A")
        self.assertEqual(flow.snapshot()["launches"], ["R", "A", "J"])
        self.assertEqual(flow.trace()["effective"]["J"], ["A"])
        self.assertEqual(flow.trace()["edges"]["C>J"], "off")

    def test_empty_for_each_policy(self):
        for policy in ("all", "any", "settled"):
            with self.subTest(policy=policy):
                flow = fork(policy=policy)
                result(flow, "empty", "R")
                self.assertEqual(flow.snapshot()["launches"], ["R"])
                self.assertEqual(flow.snapshot()["state"]["J"], "skipped")

    def test_early_any_and_late_parent(self):
        flow = fork("many", "any")
        result(flow, "start", "R", "ok", "x", "y")
        result(flow, "ack", "A")
        self.assertEqual(flow.snapshot()["launches"], ["R", "A", "B", "J"])
        self.assertEqual(flow.trace()["edges"]["C>J"], "pending")
        result(flow, "commit", "J")
        result(flow, "fail", "B", "failed")
        self.assertEqual(flow.trace()["effective"]["J"], ["A", "C"])
        self.assertEqual(flow.snapshot()["state"]["J"], "ok")
        self.assertEqual(flow.snapshot()["launches"].count("J"), 1)

    def test_mixed_faults(self):
        for policy, expected in (("all", "failed"), ("any", "failed"),
                                 ("settled", "running")):
            with self.subTest(policy=policy):
                flow = fork("many", policy)
                result(flow, "start", "R", "ok", "x", "y")
                result(flow, "first", "A", "failed")
                self.assertEqual(flow.snapshot()["state"]["J"], "waiting")
                result(flow, "second", "B", "cancelled")
                self.assertEqual(flow.snapshot()["state"]["J"], expected)
                self.assertEqual(flow.trace()["edges"]["C>J"], "cancelled")

    def test_guarded_router_failure(self):
        flow = fork()
        result(flow, "abort", "R", "cancelled")
        self.assertEqual(set(flow.trace()["edges"].values()), {"cancelled"})
        self.assertEqual(flow.snapshot()["state"]["J"], "cancelled")

    def test_atomicity_and_late_id(self):
        flow = fork()
        with self.assertRaises(ValueError):
            result(flow, "x", "A")
        with self.assertRaises(ValueError):
            result(flow, "x", "R", "ok", "x", "y")
        result(flow, "x", "R", "ok", "x")
        before = flow.snapshot()
        result(flow, "late", "B")
        with self.assertRaises(ValueError):
            result(flow, "late", "A")
        self.assertEqual(flow.snapshot(), before)

    def test_nested_output_and_isolation(self):
        flow = Scheduler({
            "nodes": {"D": {"route": "many"}, "E": {"route": "one"},
                      "F": {}, "G": {}, "H": {}},
            "edges": [["D", "E", "a"], ["D", "G", "a"], ["D", "H", None],
                      ["E", "F", "b"], ["F", "H", None]],
        })
        result(flow, "d", "D", "ok", "a")
        result(flow, "e", "E")
        trace = flow.trace()
        trace["effective"]["H"].clear()
        self.assertEqual(flow.trace()["effective"]["H"], ["D"])
        self.assertEqual(flow.snapshot()["launches"], ["D", "E", "G", "H"])

    def test_long_propagation(self):
        size = 2300
        nodes = {f"N{i}": {} for i in range(size)}
        nodes["N0"]["route"] = "one"
        edges = [[f"N{i}", f"N{i+1}", None] for i in range(size - 1)]
        edges[0][2] = "go"
        flow = Scheduler({"nodes": nodes, "edges": edges})
        result(flow, "empty", "N0")
        self.assertEqual(flow.snapshot()["state"][f"N{size-1}"], "skipped")
