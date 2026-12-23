"""Contract from the unconditional workflow release."""

import unittest

from engine import Scheduler


class Legacy(unittest.TestCase):
    def setUp(self):
        self.spec = {"nodes": {"z": {}, "a": {}, "b": {}},
                     "edges": [["b", "z", None], ["a", "z", None]]}
        self.flow = Scheduler(self.spec)

    def test_all(self):
        self.assertEqual(self.flow.snapshot()["launches"], ["a", "b"])
        self.flow.apply({"id": "one", "node": "b", "result": "ok"})
        self.assertEqual(self.flow.snapshot()["state"]["z"], "waiting")
        self.flow.apply({"id": "two", "node": "a", "result": "ok"})
        self.assertEqual(self.flow.snapshot()["launches"], ["a", "b", "z"])

    def test_reject_cycle(self):
        self.spec["edges"].append(["z", "a", None])
        with self.assertRaises(ValueError):
            Scheduler(self.spec)

    def test_fault_priority(self):
        for name, status in [("a", "cancelled"), ("b", "failed")]:
            self.flow.apply({"id": name, "node": name, "result": status})
        self.assertEqual(self.flow.snapshot()["state"]["z"], "failed")

    def test_delivery(self):
        event = {"id": "one", "node": "a", "result": "ok"}
        self.flow.apply(event)
        self.flow.apply(event)
        with self.assertRaises(ValueError):
            self.flow.apply(dict(event, result="failed"))
        self.assertEqual(self.flow.snapshot()["state"]["a"], "ok")
